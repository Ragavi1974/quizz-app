document.addEventListener("DOMContentLoaded", () => {
  const fadeTargets = document.querySelectorAll(".fade-up");
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.15 });

  fadeTargets.forEach((el) => observer.observe(el));

  const password = document.getElementById("password");
  const confirmPassword = document.getElementById("confirmPassword");
  const errorText = document.getElementById("passwordError");

  if (password && confirmPassword && errorText) {
    const validatePassword = () => {
      if (confirmPassword.value && password.value !== confirmPassword.value) {
        errorText.textContent = "Passwords do not match.";
      } else {
        errorText.textContent = "";
      }
    };

    confirmPassword.addEventListener("input", validatePassword);
    password.addEventListener("input", validatePassword);
  }

  const generateAiBtn = document.getElementById("generateAiBtn");
  const aiTopic = document.getElementById("aiTopic");
  const aiInstruction = document.getElementById("aiInstruction");
  const aiDifficulty = document.getElementById("aiDifficulty");
  const aiCount = document.getElementById("aiCount");
  const aiStatus = document.getElementById("aiStatus");
  const aiPreviewWrap = document.getElementById("aiPreviewWrap");
  const aiPreviewList = document.getElementById("aiPreviewList");
  const aiGeneratedPayload = document.getElementById("aiGeneratedPayload");

  if (
    generateAiBtn &&
    aiTopic &&
    aiInstruction &&
    aiDifficulty &&
    aiCount &&
    aiStatus &&
    aiPreviewWrap &&
    aiPreviewList &&
    aiGeneratedPayload
  ) {
    const buildQuestionCard = (question, index) => {
      return `
        <div class="list-card p-3">
          <h6 class="mb-2">Q${index + 1}. ${question.question_text}</h6>
          <div class="small text-muted">A. ${question.option_a}</div>
          <div class="small text-muted">B. ${question.option_b}</div>
          <div class="small text-muted">C. ${question.option_c}</div>
          <div class="small text-muted">D. ${question.option_d}</div>
          <div class="mt-2"><span class="badge pill-badge">Correct: ${question.correct_option}</span></div>
        </div>
      `;
    };

    generateAiBtn.addEventListener("click", async () => {
      const topic = aiTopic.value.trim();
      const teacherInstruction = aiInstruction.value.trim();
      const difficulty = aiDifficulty.value;
      const questionCount = Number(aiCount.value);

      if (!topic || !teacherInstruction) {
        aiStatus.textContent = "Topic and teacher instruction are required.";
        aiStatus.className = "small mt-2 text-danger";
        return;
      }

      aiStatus.textContent = "Generating questions...";
      aiStatus.className = "small mt-2 text-muted";
      generateAiBtn.disabled = true;

      try {
        const response = await fetch("/teacher/quiz/generate-questions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            topic: topic,
            teacher_instruction: teacherInstruction,
            difficulty: difficulty,
            question_count: questionCount
          })
        });

        const data = await response.json();
        if (!response.ok || !data.ok) {
          throw new Error(data.error || "Failed to generate questions.");
        }

        aiGeneratedPayload.value = JSON.stringify(data.questions);
        aiPreviewList.innerHTML = data.questions.map(buildQuestionCard).join("");
        aiPreviewWrap.style.display = "block";
        aiStatus.textContent = `Generated ${data.questions.length} questions. Submit to save with quiz.`;
        aiStatus.className = "small mt-2 text-success";
      } catch (err) {
        aiGeneratedPayload.value = "";
        aiPreviewWrap.style.display = "none";
        aiStatus.textContent = err.message;
        aiStatus.className = "small mt-2 text-danger";
      } finally {
        generateAiBtn.disabled = false;
      }
    });
  }
});
