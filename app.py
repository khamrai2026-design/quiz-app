# streamlit_app.py
import streamlit as st
from dotenv import load_dotenv
import json
import os
from datetime import datetime
from typing import List, Dict, Any
import streamlit as st

from models import Quiz
from gemini_client import generate_quiz_via_gemini

# load env
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

# --- constants + folders ---
QUIZ_FOLDER = "quizzes"
os.makedirs(QUIZ_FOLDER, exist_ok=True)

st.set_page_config(page_title="AI Quiz Master", layout="wide")

# Initialize session state
if "generated_papers" not in st.session_state:
    st.session_state["generated_papers"] = []
if "current_quiz" not in st.session_state:
    st.session_state["current_quiz"] = None

st.title("🧠 AI Quiz Master")
st.markdown("Generate multi-paper MCQ quizzes, review before saving, and run Practice or Exam modes.")

# Function to build prompt
def make_prompt(class_name, subject, n_questions, complexity, include_explanations, paper_seed):
    """
    Create a detailed instruction for Gemini to output a Quiz JSON matching our Pydantic schema.
    We ask for unique paper variations by including the paper_seed in instructions.
    """
    prompt = f"""
You are an exam generator. Produce a single JSON object that matches the following schema:
Quiz {{
  title: string,
  class_name: string,
  subject: string,
  questions: [
    {{
      id: int,
      question_text: string,
      options: [{{id: int, text: string}}],
      correct_option_id: int,
      difficulty: "{complexity}",
      topic: string,
      explanation: string (optional)
    }}
  ],
  paper_id: int
}}

Rules:
1. Create {n_questions} multiple-choice questions for class {class_name} on {subject}.
2. Each question must have exactly 4 options, labelled id 1..4.
3. Ensure questions are unique and vary wording across papers. Use seed: {paper_seed}.
4. If include_explanations is {str(include_explanations)} then include a short explanation (1-2 sentences) for each question; otherwise set explanation to null.
5. Set paper_id to {paper_seed}.
6. Keep each question concise (one or two sentences).
7. Response must be valid JSON only (no surrounding commentary or markdown).
    """
    return prompt

def get_subjects_from_saved_files():
    """Get list of unique subjects from saved quiz files."""
    subjects = set()
    files = [f for f in os.listdir(QUIZ_FOLDER) if f.endswith(".json") and not f.startswith("results")]
    for file in files:
        parts = file.split('_')
        if len(parts) >= 4:  # subject_class_complexity_paper_timestamp.json
            subjects.add(parts[0])
    return sorted(list(subjects))

def get_complexities_for_subject(subject):
    """Get list of complexities available for a specific subject."""
    complexities = set()
    files = [f for f in os.listdir(QUIZ_FOLDER) if f.endswith(".json") and not f.startswith("results")]
    for file in files:
        parts = file.split('_')
        if len(parts) >= 4 and parts[0] == subject:
            complexities.add(parts[2])
    return sorted(list(complexities))

def get_files_for_subject_complexity(subject, complexity):
    """Get files for specific subject and complexity."""
    files = [f for f in os.listdir(QUIZ_FOLDER) if f.endswith(".json") and not f.startswith("results")]
    filtered_files = []
    for file in files:
        parts = file.split('_')
        if len(parts) >= 4 and parts[0] == subject and parts[2] == complexity:
            filtered_files.append(file)
    return sorted(filtered_files, reverse=True)

def save_quiz_to_file(quiz_data, subject, class_name, complexity, paper_id):
    """Save quiz data to file with proper naming convention."""
    filename = f"{subject}_{class_name.replace(' ', '')}_{complexity}_paper_{paper_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.json"
    filepath = os.path.join(QUIZ_FOLDER, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(quiz_data)
    return filename

def display_quiz_preview(quiz_obj: Quiz):
    """Display a preview of the quiz for review."""
    st.markdown(f"**📋 Title:** {quiz_obj.title}")
    st.markdown(f"**🎓 Class:** {quiz_obj.class_name}")
    st.markdown(f"**📚 Subject:** {quiz_obj.subject}")
    st.markdown(f"**📄 Paper ID:** {quiz_obj.paper_id}")
    st.markdown(f"**📊 Total Questions:** {len(quiz_obj.questions)}")
    
    st.markdown("---")
    st.markdown("**📝 Questions Preview:**")
    
    for i, q in enumerate(quiz_obj.questions, 1):
        with st.expander(f"Question {i}: {q.question_text[:50]}..."):
            st.markdown(f"**Q{q.id}.** {q.question_text}")
            st.markdown("**Options:**")
            for opt in q.options:
                if opt.id == q.correct_option_id:
                    st.markdown(f"- ✅ **{opt.text}** (Correct Answer)")
                else:
                    st.markdown(f"- {opt.text}")
            st.markdown(f"**Difficulty:** {q.difficulty}")
            if hasattr(q, 'topic') and q.topic:
                st.markdown(f"**Topic:** {q.topic}")
            if q.explanation:
                st.markdown(f"**Explanation:** {q.explanation}")

# --- Sidebar Navigation ---
st.sidebar.title("🔍 Navigation")
page = st.sidebar.radio(
    "Select Page:",
    ["📚 Generate Quizzes", "📂 Quiz Library", "🎮 Practice Mode", "📝 Exam Mode", "📊 Results"]
)

# -------------------------------------------------
if page == "📚 Generate Quizzes":
    st.header("Generate New Quiz Papers")
    
    col1, col2 = st.columns([1, 2])
    
    with col1:
        with st.form("gen_form"):
            class_name = st.text_input("Class (e.g., Grade 2)", value="Grade 2")
            subject = st.text_input("Subject", value="Mathematics")
            num_questions = st.number_input("Questions per paper", min_value=5, max_value=50, value=10)
            complexity = st.selectbox("Difficulty", ["easy", "medium", "hard"], index=1)
            n_papers = st.slider("Number of paper variations", 1, 10, 1)
            include_explanations = st.checkbox("Include Explanations?", True)
            model_choice = st.selectbox("Gemini Model", ["gemini-2.5-flash", "gemini-2.5-pro"])
            gen_submit = st.form_submit_button("🚀 Generate Papers")

    with col2:
        if gen_submit:
            st.info(f"Generating {n_papers} paper(s)...")
            generated_papers = []
            
            progress_bar = st.progress(0)
            for i in range(1, n_papers + 1):
                prompt = make_prompt(class_name, subject, num_questions, complexity, include_explanations, i)
                try:
                    response = generate_quiz_via_gemini(prompt, model=model_choice, response_schema=Quiz)
                    raw_data = response.text
                    
                    # Try to parse the quiz
                    quiz_obj = Quiz.parse_raw(raw_data)
                    
                    generated_papers.append({
                        "paper_id": i,
                        "quiz_obj": quiz_obj,
                        "raw_data": raw_data,
                        "subject": subject,
                        "class_name": class_name,
                        "complexity": complexity
                    })
                    
                    progress_bar.progress(i / n_papers)
                    
                except Exception as e:
                    st.error(f"Failed to generate paper {i}: {e}")
            
            st.session_state["generated_papers"] = generated_papers
            st.success(f"✅ Generated {len(generated_papers)} papers! Review them below.")

    # Display generated papers for review
    if st.session_state.get("generated_papers"):
        st.markdown("---")
        st.header("📖 Review Generated Papers")
        
        for paper_data in st.session_state["generated_papers"]:
            quiz_obj = paper_data["quiz_obj"]
            
            st.subheader(f"Paper {paper_data['paper_id']}")
            display_quiz_preview(quiz_obj)
            
            col1, col2, col3 = st.columns([1, 1, 2])
            
            with col1:
                if st.button(f"💾 Save Paper {paper_data['paper_id']}", key=f"save_{paper_data['paper_id']}"):
                    filename = save_quiz_to_file(
                        paper_data["raw_data"],
                        paper_data["subject"],
                        paper_data["class_name"],
                        paper_data["complexity"],
                        paper_data["paper_id"]
                    )
                    st.success(f"Saved as: {filename}")
            
            with col2:
                if st.button(f"🗑️ Discard Paper {paper_data['paper_id']}", key=f"discard_{paper_data['paper_id']}"):
                    st.session_state["generated_papers"] = [
                        p for p in st.session_state["generated_papers"] 
                        if p["paper_id"] != paper_data["paper_id"]
                    ]
                    st.rerun()
            
            st.markdown("---")

# -------------------------------------------------
elif page == "📂 Quiz Library":
    st.header("Quiz Library")
    
    # Subject selection
    subjects = get_subjects_from_saved_files()
    if not subjects:
        st.warning("No quiz files found. Generate some quizzes first!")
    else:
        selected_subject = st.selectbox("1️⃣ Choose Subject", ["-- Select Subject --"] + subjects)
        
        if selected_subject != "-- Select Subject --":
            # Complexity selection for the chosen subject
            complexities = get_complexities_for_subject(selected_subject)
            selected_complexity = st.selectbox("2️⃣ Choose Complexity", ["-- Select Complexity --"] + complexities)
            
            if selected_complexity != "-- Select Complexity --":
                # File selection for the chosen subject and complexity
                files = get_files_for_subject_complexity(selected_subject, selected_complexity)
                selected_file = st.selectbox("3️⃣ Choose Quiz File", ["-- Select File --"] + files)
                
                if selected_file != "-- Select File --":
                    st.session_state["current_quiz"] = selected_file
                    
                    # Display quiz info
                    path = os.path.join(QUIZ_FOLDER, selected_file)
                    try:
                        quiz_obj = Quiz.parse_file(path)
                        st.success(f"✅ Loaded: {quiz_obj.title}")
                        
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.metric("Subject", quiz_obj.subject)
                        with col2:
                            st.metric("Questions", len(quiz_obj.questions))
                        with col3:
                            st.metric("Class", quiz_obj.class_name)
                            
                        # Quick preview
                        with st.expander("📖 Quick Preview"):
                            display_quiz_preview(quiz_obj)
                            
                    except Exception as e:
                        st.error(f"Error loading quiz: {e}")

# -------------------------------------------------
elif page == "🎮 Practice Mode":
    st.header("Practice Mode")
    if not st.session_state.get("current_quiz"):
        st.warning("Please select a quiz from the Quiz Library first.")
    else:
        path = os.path.join(QUIZ_FOLDER, st.session_state["current_quiz"])
        try:
            quiz_obj = Quiz.parse_file(path)
            st.subheader(f"📚 {quiz_obj.title} — {quiz_obj.subject}")
            
            for q in quiz_obj.questions:
                with st.container():
                    st.markdown(f"**Q{q.id}. {q.question_text}**")
                    choice = st.radio("Options", [opt.text for opt in q.options], key=f"p_{q.id}")
                    
                    if st.button(f"Check Q{q.id}", key=f"pc_{q.id}"):
                        chosen = next((o for o in q.options if o.text == choice), None)
                        if chosen and chosen.id == q.correct_option_id:
                            st.success("✅ Correct!")
                        else:
                            correct_answer = next(o.text for o in q.options if o.id == q.correct_option_id)
                            st.error(f"❌ Incorrect! Correct answer: {correct_answer}")
                        
                        if q.explanation:
                            st.info(f"💡 Explanation: {q.explanation}")
                    
                    st.markdown("---")
        except Exception as e:
            st.error(f"Error loading quiz: {e}")

# -------------------------------------------------
elif page == "📝 Exam Mode":
    st.header("Exam Mode")
    if not st.session_state.get("current_quiz"):
        st.warning("Please select a quiz from the Quiz Library first.")
    else:
        path = os.path.join(QUIZ_FOLDER, st.session_state["current_quiz"])
        try:
            quiz_obj = Quiz.parse_file(path)
            
            if not st.session_state.get("exam_started"):
                st.subheader(f"📚 {quiz_obj.title} — {quiz_obj.subject}")
                st.markdown(f"**Total Questions:** {len(quiz_obj.questions)}")
                
                minutes = st.number_input("⏱️ Exam duration (minutes)", 1, 180, 15)
                
                if st.button("🚀 Start Exam", type="primary"):
                    st.session_state["exam_started"] = True
                    st.session_state["exam_answers"] = {}
                    st.rerun()
            else:
                st.success("📝 Exam in Progress")
                st.markdown("Answer all questions below, then submit your exam.")
                
                for q in quiz_obj.questions:
                    st.markdown(f"**Q{q.id}. {q.question_text}**")
                    st.radio("Options", [opt.text for opt in q.options], key=f"e_{q.id}")
                    st.markdown("---")

                if st.button("📤 Submit Exam", type="primary"):
                    score, total = 0, len(quiz_obj.questions)
                    review = []
                    
                    for q in quiz_obj.questions:
                        sel_text = st.session_state.get(f"e_{q.id}")
                        chosen = next((o for o in q.options if o.text == sel_text), None) if sel_text else None
                        correct_answer = next(o.text for o in q.options if o.id == q.correct_option_id)
                        is_correct = chosen and chosen.id == q.correct_option_id
                        
                        if is_correct:
                            score += 1
                            
                        review.append({
                            "question": q.question_text,
                            "your_answer": sel_text or "No Answer",
                            "correct_answer": correct_answer,
                            "explanation": q.explanation,
                            "is_correct": is_correct
                        })
                    
                    # Display results
                    percentage = (score / total) * 100
                    st.markdown("---")
                    st.subheader("🎯 Exam Results")
                    
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        st.metric("Score", f"{score}/{total}")
                    with col2:
                        st.metric("Percentage", f"{percentage:.1f}%")
                    with col3:
                        grade = "🥇 Excellent" if percentage >= 90 else "🥈 Good" if percentage >= 75 else "🥉 Fair" if percentage >= 60 else "📚 Needs Improvement"
                        st.metric("Grade", grade)
                    
                    # Answer review
                    st.subheader("📖 Answer Review")
                    for idx, r in enumerate(review, 1):
                        with st.expander(f"Question {idx} - {'✅' if r['is_correct'] else '❌'}"):
                            st.markdown(f"**Question:** {r['question']}")
                            st.markdown(f"**Your Answer:** {r['your_answer']}")
                            st.markdown(f"**Correct Answer:** {r['correct_answer']}")
                            if r["explanation"]:
                                st.info(f"**Explanation:** {r['explanation']}")

                    # Save results
                    results_path = os.path.join(QUIZ_FOLDER, f"results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
                    with open(results_path, "w", encoding="utf-8") as f:
                        json.dump({
                            "quiz_file": st.session_state["current_quiz"],
                            "score": score,
                            "total": total,
                            "percentage": percentage,
                            "timestamp": datetime.now().isoformat(),
                            "review": review
                        }, f, indent=2)
                    
                    st.success(f"Results saved to: {os.path.basename(results_path)}")
                    
                    # Reset exam state
                    st.session_state["exam_started"] = False
                    if st.button("Take Another Exam"):
                        st.rerun()
                        
        except Exception as e:
            st.error(f"Error loading quiz: {e}")

# -------------------------------------------------
elif page == "📊 Results":
    st.header("Exam Results History")
    result_files = sorted([f for f in os.listdir(QUIZ_FOLDER) if f.startswith("results")], reverse=True)
    
    if not result_files:
        st.info("No exam results found yet. Take some exams first!")
    else:
        for rf in result_files:
            try:
                with open(os.path.join(QUIZ_FOLDER, rf), "r") as f:
                    data = json.load(f)
                
                with st.expander(f"📊 {rf} - Score: {data['score']}/{data['total']} ({data.get('percentage', 0):.1f}%)"):
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        st.metric("Quiz File", data.get('quiz_file', 'Unknown'))
                    with col2:
                        st.metric("Score", f"{data['score']}/{data['total']}")
                    with col3:
                        st.metric("Date", data.get('timestamp', 'Unknown')[:10] if data.get('timestamp') else 'Unknown')
                    
                    if 'review' in data:
                        st.markdown("**Question-wise Performance:**")
                        correct_count = sum(1 for r in data['review'] if r.get('is_correct', False))
                        st.progress(correct_count / len(data['review']))
                        
            except Exception as e:
                st.error(f"Error reading result file {rf}: {e}")
