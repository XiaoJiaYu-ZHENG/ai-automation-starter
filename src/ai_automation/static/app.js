const FIELD_LABELS = {
  company: "公司",
  industry: "行业",
  budget_cny: "人民币预算",
  requirement: "客户需求",
};

const REASON_LABELS = {
  high_value_budget: "预算达到 10 万元门槛",
  urgent_requirement: "需求包含紧急时间关键词",
};

const MISSING_LABELS = {
  company: "缺少公司名称",
  industry: "缺少行业信息",
  budget_cny: "预算未明确",
  requirement: "需求描述不足",
};

const EXAMPLES = {
  urgent:
    "我们是星河智能，一家做智能硬件的公司。最近在评估客户线索自动化处理方案，预算大约 15 万元，希望本周就能看到完整方案和报价，请尽快安排负责人联系我。",
  normal:
    "你好，我们是明德教育，目前想了解一下课程助手的标准功能和收费方式，预算大约 3 万元。暂时不着急上线，希望先拿到产品资料。",
  incomplete:
    "我们是一家刚开的零售门店，想先了解一下 AI 能帮我们做什么，预算还没定，具体需求也还在讨论中，可以有人先介绍一下吗？",
};

const form = document.querySelector("#analyzeForm");
const inquiryInput = document.querySelector("#inquiryInput");
const analyzeButton = document.querySelector("#analyzeButton");
const buttonLabel = analyzeButton.querySelector(".button-label");
const charCount = document.querySelector("#charCount");
const emptyState = document.querySelector("#emptyState");
const loadingState = document.querySelector("#loadingState");
const errorState = document.querySelector("#errorState");
const errorMessage = document.querySelector("#errorMessage");
const resultContent = document.querySelector("#resultContent");
const apiStatus = document.querySelector("#apiStatus");
const apiStatusText = document.querySelector("#apiStatusText");

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) {
    element.className = className;
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function formatBudget(value) {
  if (value === null) {
    return "未提供";
  }
  if (value === 0) {
    return "¥0（待确认）";
  }
  return `¥${value.toLocaleString("zh-CN")}`;
}

function showState(stateName) {
  emptyState.hidden = stateName !== "empty";
  loadingState.hidden = stateName !== "loading";
  errorState.hidden = stateName !== "error";
  resultContent.hidden = stateName !== "result";
}

function updateCounter() {
  charCount.textContent = String(inquiryInput.value.length);
}

function setLoading(isLoading) {
  analyzeButton.disabled = isLoading;
  buttonLabel.textContent = isLoading ? "正在分析…" : "生成分析与跟进建议";
  inquiryInput.readOnly = isLoading;
}

async function checkHealth() {
  try {
    const response = await fetch("/api/health");
    const data = await response.json();
    if (data.configured) {
      apiStatus.className = "system-status ready";
      apiStatusText.textContent = `DeepSeek 已配置 · ${data.model}`;
      return;
    }
    apiStatus.className = "system-status warning";
    apiStatusText.textContent = "待配置模型 API Key";
  } catch {
    apiStatus.className = "system-status warning";
    apiStatusText.textContent = "无法连接本地服务";
  }
}

function buildFieldCard(label, value, isMissing) {
  const card = makeElement("div", `field-card${isMissing ? " missing" : ""}`);
  card.append(
    makeElement("span", "", label),
    makeElement("strong", "", value),
  );
  return card;
}

function buildReasonList(assessment) {
  const list = makeElement("ul", "reason-list");
  if (assessment.reasons.length === 0) {
    list.append(makeElement("li", "neutral", "未命中高优先级规则"));
  } else {
    assessment.reasons.forEach((reason) => {
      list.append(
        makeElement("li", "", REASON_LABELS[reason] || reason),
      );
    });
  }

  assessment.missing_info.forEach((field) => {
    list.append(
      makeElement(
        "li",
        "warning",
        MISSING_LABELS[field] || `待补充：${field}`,
      ),
    );
  });
  return list;
}

async function copyReply(text, button) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const helper = document.createElement("textarea");
      helper.value = text;
      helper.setAttribute("readonly", "");
      helper.className = "clipboard-helper";
      document.body.append(helper);
      helper.select();
      document.execCommand("copy");
      helper.remove();
    }
    button.textContent = "已复制";
    window.setTimeout(() => {
      button.textContent = "复制回复";
    }, 1500);
  } catch {
    button.textContent = "复制失败";
  }
}

function renderAssessment(assessment) {
  resultContent.replaceChildren();

  const hero = makeElement("div", "result-hero");
  const badgeRow = makeElement("div", "badge-row");

  const priorityBadge = makeElement(
    "span",
    `badge ${assessment.priority === "high" ? "badge-high" : "badge-normal"}`,
    assessment.priority === "high" ? "高优先级" : "普通线索",
  );
  const reviewBadge = makeElement(
    "span",
    `badge ${assessment.human_review ? "badge-review" : "badge-clear"}`,
    assessment.human_review ? "需要人工审核" : "可进入下一步跟进",
  );
  const confidence = makeElement(
    "span",
    "confidence",
    `模型自评置信度 ${Math.round(assessment.confidence * 100)}%`,
  );
  badgeRow.append(priorityBadge, reviewBadge, confidence);
  hero.append(
    badgeRow,
    makeElement("p", "result-summary", assessment.summary),
  );
  resultContent.append(hero);

  const fieldsSection = makeElement("section", "");
  fieldsSection.append(makeElement("h3", "section-label", "提取到的信息"));
  const fieldGrid = makeElement("div", "field-grid");
  const fieldValues = {
    company: assessment.company || "未提供",
    industry: assessment.industry || "未提供",
    budget_cny: formatBudget(assessment.budget_cny),
    requirement: assessment.requirement,
  };
  Object.entries(FIELD_LABELS).forEach(([field, label]) => {
    const isMissing =
      assessment.missing_info.includes(field) ||
      (field === "company" && assessment.company === null) ||
      (field === "industry" && assessment.industry === null) ||
      (field === "budget_cny" && assessment.budget_cny === null);
    fieldGrid.append(buildFieldCard(label, fieldValues[field], isMissing));
  });
  fieldsSection.append(fieldGrid);
  resultContent.append(fieldsSection);

  const rationale = makeElement("section", "rationale-card");
  rationale.append(
    makeElement("h3", "section-label", "判断依据与待确认项"),
    buildReasonList(assessment),
  );
  const rationaleMeta = makeElement(
    "p",
    "rationale-meta",
    "优先级与人工审核标记由本地规则计算，不由模型自由决定。",
  );
  rationale.append(rationaleMeta);
  resultContent.append(rationale);

  const actionCard = makeElement("section", "action-card");
  actionCard.append(
    makeElement("h3", "section-label", "建议下一步动作"),
    makeElement("p", "", assessment.recommended_action),
  );
  resultContent.append(actionCard);

  const replyCard = makeElement("section", "reply-card");
  const replyHeader = makeElement("div", "reply-header");
  const copyButton = makeElement("button", "copy-button", "复制回复");
  copyButton.type = "button";
  copyButton.addEventListener("click", () => {
    copyReply(assessment.suggested_reply, copyButton);
  });
  replyHeader.append(
    makeElement("h3", "section-label", "建议回复草稿"),
    copyButton,
  );
  replyCard.append(
    replyHeader,
    makeElement("p", "", assessment.suggested_reply),
  );
  resultContent.append(replyCard);

  showState("result");
}

async function analyzeInquiry(inquiry) {
  setLoading(true);
  showState("loading");

  try {
    const response = await fetch("/api/assess", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ inquiry }),
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error(data.error || "分析失败，请稍后重试");
    }
    renderAssessment(data.assessment);
  } catch (error) {
    errorMessage.textContent =
      error instanceof Error ? error.message : "未知错误";
    showState("error");
  } finally {
    setLoading(false);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const inquiry = inquiryInput.value.trim();
  if (!inquiry) {
    inquiryInput.focus();
    inquiryInput.setCustomValidity("请先输入客户原始咨询");
    inquiryInput.reportValidity();
    return;
  }
  inquiryInput.setCustomValidity("");
  analyzeInquiry(inquiry);
});

inquiryInput.addEventListener("input", () => {
  inquiryInput.setCustomValidity("");
  updateCounter();
});

inquiryInput.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    form.requestSubmit();
  }
});

document.querySelectorAll("[data-example]").forEach((button) => {
  button.addEventListener("click", () => {
    const example = EXAMPLES[button.dataset.example];
    if (example) {
      inquiryInput.value = example;
      updateCounter();
      inquiryInput.focus();
    }
  });
});

updateCounter();
checkHealth();
