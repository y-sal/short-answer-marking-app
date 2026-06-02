from flask import Flask, render_template, request, redirect, url_for, session
from dotenv import load_dotenv
from groq import Groq
import os
import json
import re

# Load API key from .env file
load_dotenv()

app = Flask(__name__)
app.secret_key = "change-this-secret-key"

QUESTIONS_FILE = "questions.json"


def load_questions():
    """Read questions from the JSON question bank."""
    with open(QUESTIONS_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def get_score_level(score):
    """Choose feedback colour category."""
    if score >= 4:
        return "good"
    elif score >= 2:
        return "partial"
    return "needs-work"


def get_score_message(score):
    """Choose simple feedback heading."""
    if score >= 4:
        return "Good answer"
    elif score >= 2:
        return "Partially correct"
    return "Needs improvement"


def mark_answer(question_text, correct_answer, student_answer):
    """Send the answer to Groq API and return score and feedback."""
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        return 0, f"API key is missing. Correct answer: {correct_answer}"

    client = Groq(api_key=api_key)

    prompt = f"""
You are marking a short-answer question for a learner.

Question: {question_text}
Correct answer: {correct_answer}
Student answer: {student_answer}

Mark the student answer from 0 to 5.
Accept answers that have the same meaning as the correct answer.
The learner may write a longer sentence.
Give short feedback in simple language.
The feedback MUST mention the correct answer.

Return your response exactly in this format:
Score: number/5
Feedback: your feedback here
"""

    try:
        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=160
        )

        result_text = response.choices[0].message.content

        # Extract score from the model response
        score_match = re.search(r"Score:\s*(\d+(?:\.\d+)?)", result_text, re.IGNORECASE)
        score = float(score_match.group(1)) if score_match else 0
        score = max(0, min(score, 5))

        #feedback from the model response
        feedback_match = re.search(r"Feedback:\s*(.*)", result_text, re.IGNORECASE | re.DOTALL)
        feedback = feedback_match.group(1).strip() if feedback_match else result_text

        # correct answer is shown
        if correct_answer.lower() not in feedback.lower():
            feedback = f"{feedback} Correct answer: {correct_answer}."

        return score, feedback

    except Exception:
        return 0, f"There was a problem connecting to the marking API. Correct answer: {correct_answer}."


@app.route("/", methods=["GET", "POST"])
def index():
    """Home page: enter name and select subject."""
    questions = load_questions()
    subjects = sorted(list(set(q["subject"] for q in questions)))

    if request.method == "POST":
        student_name = request.form.get("student_name", "").strip()
        subject = request.form.get("subject", "Database")

        if not student_name:
            return render_template("index.html", subjects=subjects, error="Please enter your name.")

        # Save quiz details in session
        session["student_name"] = student_name
        session["subject"] = subject
        session["question_index"] = 0
        session["total_score"] = 0
        session["answers_count"] = 0

        return redirect(url_for("quiz"))

    return render_template("index.html", subjects=subjects)


@app.route("/quiz", methods=["GET", "POST"])
def quiz():
    """Quiz page: show question and mark answer."""
    questions = load_questions()
    subject = session.get("subject", "Database")
    subject_questions = [q for q in questions if q["subject"] == subject]

    if not subject_questions:
        return render_template("quiz.html", error="No questions are available for this subject.")

    question_index = session.get("question_index", 0)

    if question_index >= len(subject_questions):
        return redirect(url_for("summary"))

    current_question = subject_questions[question_index]
    score = None
    feedback = None
    error = None
    score_level = None
    score_message = None

    if request.method == "POST":
        student_answer = request.form.get("student_answer", "").strip()

        #check for empty answers
        if not student_answer:
            error = "Please enter an answer before submitting."
        else:
            score, feedback = mark_answer(
                current_question["question_text"],
                current_question["correct_answer"],
                student_answer
            )

            score_level = get_score_level(score)
            score_message = get_score_message(score)

            # save score and go to next question
            session["total_score"] = session.get("total_score", 0) + score
            session["answers_count"] = session.get("answers_count", 0) + 1
            session["question_index"] = question_index + 1

    progress = int(((question_index + 1) / len(subject_questions)) * 100)

    return render_template(
        "quiz.html",
        question=current_question,
        question_number=question_index + 1,
        total_questions=len(subject_questions),
        progress=progress,
        score=score,
        feedback=feedback,
        score_level=score_level,
        score_message=score_message,
        error=error,
        subject=subject
    )


@app.route("/next")
def next_question():
    """Move to the next question."""
    return redirect(url_for("quiz"))


@app.route("/summary")
def summary():
    """Show final quiz result."""
    total_score = session.get("total_score", 0)
    answers_count = session.get("answers_count", 0)
    max_score = answers_count * 5
    student_name = session.get("student_name", "Student")
    subject = session.get("subject", "Subject")

    percentage = round((total_score / max_score) * 100) if max_score > 0 else 0

    if percentage >= 70:
        final_message = "Great work!"
        final_level = "good"
    elif percentage >= 40:
        final_message = "Good effort"
        final_level = "partial"
    else:
        final_message = "Keep practising"
        final_level = "needs-work"

    return render_template(
        "summary.html",
        student_name=student_name,
        subject=subject,
        total_score=total_score,
        max_score=max_score,
        answers_count=answers_count,
        percentage=percentage,
        final_message=final_message,
        final_level=final_level
    )


@app.route("/restart")
def restart():
    """Return to home and clear current quiz."""
    session.clear()
    return redirect(url_for("index"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
