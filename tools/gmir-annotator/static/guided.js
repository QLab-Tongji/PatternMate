const state = {
  schema: null,
  cases: [],
  current: null,
  stage: "manufacturing",
  semanticStep: 0,
  queueFilter: "todo",
  batchFilter: "all",
  queueVisibleLimit: 50,
  search: "",
  zoom: 1,
  dxfZoom: 1,
  dxfViewMode: "layer",
  dxfCompareMode: "annotated",
  dxfAnnotationLevel: "atom",
  manufacturingRound: "foundation",
  dxfBoxSelect: false,
  dxfActiveLayer: null,
  dxfSelectedEntity: null,
  dxfSelectedEntities: [],
  dxfBaseViewBox: null,
  dxfReport: null,
  dxfSourceEntities: [],
  dxfLoadToken: 0,
  activeNotchRelationType: "",
  pendingNotchPair: null,
  annotationHistory: [],
  annotationSnapshot: "",
  historyApplying: false,
  writebackPreview: null,
  dxfUploadLog: [],
  focusedSeamCandidateId: "",
  vlmRunning: false,
  dxfDraft: { line_role: "cut_line", edge_semantic: "unknown", piece_role: "unknown", seam_allowance_mm: "", edge_chain_id: "", piece_instance_id: "", seam_pair_id: "", paired_chain_id: "" },
  pieceGroup: "neckline",
  pieceBranch: {},
  saveTimer: null,
  saving: false,
  uploadingDxf: false,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

const SEMANTIC_STEPS = [
  { title: "品类与穿着对象", short: "品类", help: "先核对品类和穿着对象；后续裁片与线条标签会按这里的品类自动切换。", fields: ["sample.category", "sample.target_gender"] },
  { title: "使用场景", short: "场景", help: "选择这件服装适合的使用场景，可多选。", fields: ["scene.usage"] },
  { title: "视觉风格", short: "风格", help: "按主要视觉维度选择风格，可多选。", fields: ["visual_style.style_tags"] },
  { title: "身体个性化", short: "身体个性", help: "确认覆盖度、合体度、活动度、视觉中心和面料舒适度。", fields: ["body_culture.coverage", "body_culture.fit", "body_culture.activity", "body_culture.visual_focus", "body_culture.fabric_skin_friendliness"] },
  { title: "体型及廓形", short: "体型廓形", help: "分别确认体型表达与服装整体廓形。", fields: ["body_type.general_shape", "silhouette.shape"] },
];

const MANUFACTURING_ROUNDS = [
  { key: "foundation", level: "design", title: "设计语义", help: "先确认品类、风格、使用场景、廓形和穿着对象；VLM 预填后人工只改明显错误。" },
  { key: "edge", level: "piece", title: "裁片角色", help: "按品类标注前片、后片、袖片、领条、门襟、帽片等裁片实例。" },
  { key: "seam", level: "atom", title: "线条角色", help: "逐根标注独立线段：裁片边界、领口、袖窿、肩线、侧缝、纱向、缝份、刀口标记等；不会把整块裁片作为一条线。" },
  { key: "notch", level: "relation", title: "缝合刀口关系", help: "只核对成对刀口标记和对位关系，把刀口挂到正确边链，再确认缝合配对。" },
];

const MULTI_VALUE_KEYS = new Set(["usage", "style_tags", "processes", "piece_classes"]);

const PIECE_TAXONOMY = [
  { key: "neckline", label: "领口", branches: [
    { key: "shirt", label: "衬衫领", leaves: [["neckline.shirt.point", "尖领"], ["neckline.shirt.stand", "立领"], ["neckline.shirt.round", "圆领"], ["neckline.shirt.bow_tie", "蝴蝶结系带领"]] },
    { key: "tshirt", label: "T恤领", leaves: [["neckline.tshirt.round", "圆领"], ["neckline.tshirt.v", "V领"], ["neckline.tshirt.polo", "POLO领"], ["neckline.tshirt.square", "方领"]] },
  ] },
  { key: "cuff", label: "袖口", branches: [
    { key: "shirt", label: "衬衫", leaves: [["cuff.shirt.double_fold", "双层翻折袖口"], ["cuff.shirt.single_fold", "单折袖口"], ["cuff.shirt.cuff", "袖克夫"]] },
    { key: "tshirt", label: "T恤", leaves: [["cuff.tshirt.rib", "罗纹收口"], ["cuff.tshirt.plain", "平袖口"]] },
  ] },
  { key: "body", label: "前后片", branches: [
    { key: "front", label: "前片", leaves: [["body.front.plain", "无省无褶前片"], ["body.front.waist_dart", "收腰省前片"], ["body.front.waist_pleat", "腰部加褶前片"], ["body.front.shoulder_pleat", "肩部加褶前片"]] },
    { key: "back", label: "后片", leaves: [["body.back.shoulder_yoke", "有肩育克"]] },
    { key: "placket", label: "门襟", leaves: [["body.placket", "门襟"]] },
  ] },
  { key: "sleeve", label: "袖子", branches: [
    { key: "fitted", label: "合体袖", leaves: [["sleeve.fitted", "合体袖"]] },
    { key: "loose", label: "宽松袖", leaves: [["sleeve.loose.straight", "直筒袖"], ["sleeve.loose.trumpet", "喇叭袖"], ["sleeve.loose.lantern_pleated", "灯笼袖 / 带褶袖"]] },
  ] },
];

const LINE_ROLES = [
  ["net_boundary", "净样线"], ["cut_line", "裁剪线"], ["seam_allowance", "缝份线"], ["stitch_line", "缝合线"],
  ["construction", "结构线"], ["fold_line", "折线"], ["dart", "省道"], ["grainline", "纱向线"], ["notch", "刀口"],
];
const EDGE_SEMANTICS = [
  ["unknown", "暂不指定"], ["front_neckline", "前领口"], ["back_neckline", "后领口"], ["shoulder", "肩缝"],
  ["armhole", "袖窿"], ["side_seam", "侧缝"], ["hem", "下摆"], ["sleeve_cap", "袖山"], ["cuff_edge", "袖口"],
];
const PIECE_ROLES = [["unknown", "暂不指定"], ["front_body", "前片"], ["back_body", "后片"], ["sleeve", "袖片"], ["collar", "领片"], ["cuff", "袖口片"], ["placket", "门襟"]];
const PIECE_ROLES_BY_CATEGORY = {
  tshirt: [["unknown", "暂不指定"], ["front_body", "前身片"], ["back_body", "后身片"], ["sleeve", "袖片"], ["neck_binding", "领条"], ["neck_rib", "领罗纹"]],
  shirt: [["unknown", "暂不指定"], ["front_left", "左前片"], ["front_right", "右前片"], ["back_body", "后片"], ["back_yoke", "后过肩"], ["sleeve_left", "左袖"], ["sleeve_right", "右袖"], ["collar", "领面"], ["collar_stand", "领座"], ["collar_interlining", "领衬"], ["front_placket", "门襟"], ["button_placket", "扣位条"], ["buttonhole_placket", "扣眼侧门襟"], ["cuff", "袖克夫"], ["sleeve_placket", "袖叉"], ["sleeve_placket_extension", "袖叉加长片"], ["patch_pocket", "贴袋"], ["flap", "袋盖"], ["loop", "袢带"]],
  hoodie: [["unknown", "暂不指定"], ["front_body", "前身"], ["back_body", "后身"], ["sleeve", "袖片"], ["hood_left", "帽左片"], ["hood_right", "帽右片"], ["hood_lining", "帽里"], ["kangaroo_pocket", "袋鼠袋"], ["pocket_bag", "袋布"], ["rib_cuff", "袖口罗纹"], ["rib_hem", "下摆罗纹"], ["drawstring_channel", "帽绳通道"], ["zipper_placket", "拉链门襟"]],
};
const LINE_ROLES_BY_CATEGORY = {
  tshirt: [["pattern_boundary", "裁片外轮廓"], ["neckline", "领口线"], ["armhole_front", "前袖窿"], ["armhole_back", "后袖窿"], ["shoulder_line", "肩线"], ["side_seam", "侧缝"], ["hem_line", "下摆线"], ["sleeve_hem", "袖口线"], ["shoulder_seam", "肩缝"], ["armhole_seam", "袖窿缝"], ["sleeve_underarm_seam", "袖底缝"], ["neck_binding_line", "领口包边线"]],
  shirt: [["pattern_boundary", "裁片边界"], ["neckline", "领口"], ["armhole_front", "前袖窿"], ["armhole_back", "后袖窿"], ["shoulder_seam", "肩缝"], ["side_seam", "侧缝"], ["center_front", "前中线"], ["center_back", "后中线"], ["hem_line", "下摆"], ["yoke_cut", "育克分割线"], ["yoke_seam", "过肩缝"], ["collar_attach_line", "装领线"], ["collar_roll_line", "领折线"], ["placket_line", "门襟线"], ["cuff_attach_line", "袖克夫线"], ["sleeve_placket_line", "袖叉线"], ["pocket_position_line", "口袋定位线"]],
  hoodie: [["pattern_boundary", "裁片边界"], ["neckline", "领口 / 帽口连接"], ["hood_edge", "帽口边"], ["hood_center_seam", "帽中缝"], ["shoulder_seam", "肩缝"], ["armhole_seam", "袖窿缝"], ["side_seam", "侧缝"], ["sleeve_underarm_seam", "袖底缝"], ["rib_cuff_attach", "袖口罗纹接缝"], ["rib_hem_attach", "下摆罗纹接缝"], ["pocket_position_line", "口袋定位线"], ["zipper_line", "拉链 / 门襟线"], ["drawstring_channel", "帽绳通道线"], ["seam_allowance", "缝份线"], ["grainline", "纱向"], ["notch", "刀口标记"]],
};
const SEMANTIC_LINE_ROLE_EXTRAS = {
  tshirt: [["construction_vertical", "纵向结构线"], ["construction_horizontal", "横向结构线"]],
  shirt: [["construction_vertical", "纵向结构线"], ["construction_horizontal", "横向结构线"]],
  hoodie: [["front_neckline", "前领口"], ["back_neckline", "后领口"], ["armhole_front", "前袖窟"], ["armhole_back", "后袖窟"], ["sleeve_cap", "袖山线"]],
};
const NOTCH_RELATIONS_BY_CATEGORY = {
  tshirt: [
    { id: "front_panel_back_panel", label: "前片—后片", side_a: "前片", side_b: "后片" },
    { id: "armhole_body_sleeve", label: "袖窿", side_a: "衣身", side_b: "袖子" },
    { id: "side_seam_front_back", label: "侧缝", side_a: "前片", side_b: "后片" },
    { id: "sleeve_underarm_front_back", label: "袖底缝", side_a: "袖前", side_b: "袖后" },
    { id: "neckline_rib", label: "领口", side_a: "领围", side_b: "罗纹" },
    { id: "sleeve_hem_fold", label: "袖口", side_a: "袖口", side_b: "卷边" },
    { id: "body_hem_fold", label: "下摆", side_a: "衣身", side_b: "折边" },
  ],
  shirt: [
    { id: "shoulder_front_back_yoke", label: "肩缝", side_a: "前片", side_b: "后片 / Yoke" },
    { id: "back_yoke_attach", label: "后覆势", side_a: "Yoke", side_b: "Back" },
    { id: "side_seam_front_back", label: "侧缝", side_a: "前片", side_b: "后片" },
    { id: "armhole_sleeve_body", label: "袖窿", side_a: "袖子", side_b: "衣身" },
    { id: "collar_stand_neckline", label: "领座", side_a: "领座", side_b: "领口" },
    { id: "collar_collar_stand", label: "领面", side_a: "领面", side_b: "领座" },
    { id: "placket_front_panel", label: "门襟", side_a: "前片", side_b: "门襟" },
    { id: "sleeve_placket_extension", label: "袖叉", side_a: "袖片", side_b: "叉条" },
    { id: "cuff_sleeve_hem", label: "袖口", side_a: "袖口", side_b: "克夫" },
    { id: "pocket_front_panel", label: "口袋", side_a: "袋布", side_b: "前片" },
  ],
  hoodie: [
    { id: "shoulder_seam", label: "肩缝对位", side_a: "前身肩线", side_b: "后身肩线" },
    { id: "armhole_attach", label: "袖山—袖窿对位", side_a: "袖窿", side_b: "袖山" },
    { id: "side_seam", label: "侧缝对位", side_a: "前身侧缝", side_b: "后身侧缝" },
    { id: "hood_neckline_attach", label: "帽片—领口对位", side_a: "领口", side_b: "帽片下口" },
    { id: "rib_cuff_attach", label: "袖口罗纹对位", side_a: "袖口", side_b: "袖口罗纹" },
    { id: "rib_hem_attach", label: "下摆罗纹对位", side_a: "下摆", side_b: "下摆罗纹" },
  ],
};
NOTCH_RELATIONS_BY_CATEGORY.hoodie.push(
  { id: "sleeve_underarm", label: "袖底缝对位", side_a: "袖底前段", side_b: "袖底后段" },
  { id: "hood_center_anchor", label: "帽中定位点", side_a: "帽中刀口", side_b: "可保留单点", allow_single: true },
  { id: "pocket_anchor", label: "口袋定位点", side_a: "口袋定位", side_b: "可保留单点", allow_single: true },
);
const WRITEBACK_LAYERS = {
  net_boundary: "AI4M_NET", cut_line: "AI4M_CUT", seam_allowance: "AI4M_SEAM_ALLOWANCE", stitch_line: "AI4M_STITCH",
  construction: "AI4M_INTERNAL", fold_line: "AI4M_FOLD", dart: "AI4M_DART", grainline: "AI4M_GRAIN", notch: "AI4M_NOTCH",
};

const LABELS = {
  category: "服装品类", target_gender: "性别偏好", shape: "整体廓型", collar_family: "领型大类",
  usage: "使用场景", style_tags: "视觉风格", coverage: "覆盖度", fit: "合体度", activity: "活动度",
  visual_focus: "视觉中心", fabric_skin_friendliness: "面料舒适度", general_shape: "体型表达",
  sleeve_family: "袖型", front_panel: "前片结构", lightness: "面料厚薄", elasticity: "面料弹力", processes: "加工工艺",
  tshirt: "T恤", shirt: "衬衫", hoodie: "卫衣", polo: "POLO衫", blouse: "女衬衫", other: "其他", unknown: "看不出来",
  male: "男装", female: "女装", unisex: "中性", X: "X型", H: "H型", A: "A型", T: "T型", O: "O型", oversize: "宽松型",
  shirt_collar: "衬衫领", tshirt_collar: "T恤领", stand_collar: "立领", none: "无", shirt_sleeve: "衬衫袖",
  tshirt_sleeve: "T恤袖", sleeveless: "无袖", raglan: "插肩袖", drop_shoulder: "落肩袖", no_placket: "无门襟",
  concealed_front_placket: "暗门襟", exposed_front_placket: "明门襟", chest_placket: "胸前门襟", lightweight: "轻薄", medium: "中等",
  heavy: "厚重", low: "低", high: "高", pleating: "压褶", printing: "印花", embroidery: "绣花", brushing: "磨毛",
  binding: "包边", tie_dye: "扎染", washing: "水洗", laser_cut: "激光切割", front_body: "前片", back_body: "后片",
  sleeve: "袖片", collar: "领片", cuff: "袖口", placket: "门襟", yoke: "育克", pocket: "口袋", neckline: "领口",
  shoulder: "肩缝", side_seam: "侧缝", armhole: "袖窿", sleeve_cap: "袖山", hem: "下摆", cuff_edge: "袖口边",
  seam_allowance: "缝份线",
  approved: "已确认", pending: "待确认", needs_fix: "有问题",
  missing_dxf: "缺少 DXF 文件", no_entities_parsed: "未解析到任何线条", no_text_entities: "未发现文字标注",
  text_mojibake_risk: "部分中文可能乱码", no_closed_contour_candidates: "未找到闭合外轮廓",
  many_unknown_line_types: "较多线条类型待确认", many_unknown_piece_roles: "较多裁片角色待确认",
  workplace: "职场", casual: "休闲", fashion: "时尚", time_specific: "时尚", sports: "运动",
  conservative: "保守", hot_girl: "辣妹", retro: "复古", niche: "小众",
  tight: "紧身", fitted: "合体", regular: "常规", relaxed: "宽松", oversized: "超宽松",
  upper_body: "上半身", waist: "腰部", chest: "胸部", soft: "柔软亲肤", structured: "挺括", rough: "偏粗糙",
  full: "丰满", healthy: "健康", slender: "纤细",
};

const FIELD_VALUE_LABELS = {
  coverage: { high: "高覆盖", medium: "适中", low: "低覆盖", unknown: "看不出来" },
  activity: { high: "活动度高", medium: "活动度中", low: "活动度低", unknown: "看不出来" },
  visual_focus: { upper_body: "上半身", waist: "腰部", shoulder: "肩部", chest: "胸部", neckline: "领口", none: "无明显视觉中心", unknown: "看不出来" },
};

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error((await response.text()) || response.statusText);
  return response.json();
}

function caseApi(caseId, action = "") {
  const params = new URLSearchParams({ caseId });
  if (action) params.set("action", action);
  return `/api/cases?${params}`;
}

function label(value) { return LABELS[value] || String(value || "未填写"); }
function caseBatch(itemOrId) {
  if (typeof itemOrId === "object" && itemOrId?.annotation_batch) return itemOrId.annotation_batch;
  const caseId = typeof itemOrId === "object" ? itemOrId?.case_id : itemOrId;
  const digits = String(caseId || "").replace(/\D/g, "");
  return digits && Number(digits.at(-1)) % 2 ? "B" : "A";
}
function fieldValueLabel(key, value) { return FIELD_VALUE_LABELS[key]?.[value] || label(value); }
function getByPath(obj, path, fallback = undefined) { return path.split(".").reduce((value, key) => value?.[key], obj) ?? fallback; }
function setByPath(obj, path, value) {
  const keys = path.split(".");
  let cursor = obj;
  keys.slice(0, -1).forEach((key) => { cursor[key] ||= {}; cursor = cursor[key]; });
  cursor[keys.at(-1)] = value;
}

async function init() {
  document.body.classList.toggle("manufacturing-mode", state.stage === "manufacturing");
  bindEvents();
  try {
    const [schema, caseResult] = await Promise.all([api("/api/schema"), api("/api/cases")]);
    state.schema = schema;
    state.cases = caseResult.cases || [];
    await loadDxfUploadLog(false);
    setSaveState("已连接", "ok");
    renderQueue();
    const preferred = filteredCases()[0] || state.cases.find((item) => item.has_dxf) || state.cases[0];
    if (preferred) await selectCase(preferred.case_id);
  } catch (error) {
    setSaveState("连接失败", "bad");
    showToast(`读取失败：${error.message}`);
  }
}

function bindEvents() {
  $("#semanticStage")?.addEventListener("click", () => setStage("semantic"));
  $("#manufacturingStage")?.addEventListener("click", () => setStage("manufacturing"));
  $$('[data-top-manufacturing-round]').forEach((button) => button.addEventListener("click", () => {
    if (isCompletionPoolView()) return;
    if (state.stage !== "manufacturing") setStage("manufacturing");
    setManufacturingRound(button.dataset.topManufacturingRound);
  }));
  $("#caseSearch").addEventListener("input", (event) => {
    state.search = event.target.value.trim().toLowerCase();
    state.queueVisibleLimit = 50;
    renderQueue();
  });
  $("#caseSearch").addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const match = filteredCases()[0];
    if (match) selectCase(match.case_id);
  });
  $("#clearCaseSearch").addEventListener("click", () => {
    $("#caseSearch").value = "";
    state.search = "";
    renderQueue();
    $("#caseSearch").focus();
  });
  $$(".batch-filter").forEach((button) => button.addEventListener("click", () => {
    state.batchFilter = button.dataset.batch;
    state.queueVisibleLimit = 50;
    $$(".batch-filter").forEach((item) => item.classList.toggle("active", item === button));
    renderQueue();
  }));
  $("#uploadDxfButton").addEventListener("click", () => $("#uploadDxfInput").click());
  $("#uploadDxfInput").addEventListener("change", (event) => uploadReplacementDxfs([...event.target.files]));
  $("#dxfUploadLogButton").addEventListener("click", async () => {
    await loadDxfUploadLog();
    $("#dxfUploadLogDialog").showModal();
  });
  $("#closeDxfUploadLog").addEventListener("click", () => $("#dxfUploadLogDialog").close());
  $$(".filter-button").forEach((button) => button.addEventListener("click", () => {
    state.queueFilter = button.dataset.filter;
    state.queueVisibleLimit = 50;
    $$(".filter-button").forEach((item) => item.classList.toggle("active", item === button));
    renderQueue();
    renderCurrent();
  }));
  $("#previousStep").addEventListener("click", previousStep);
  $("#nextStep").addEventListener("click", nextStep);
  $("#finishStage").addEventListener("click", finishStage);
  $("#flagIssue").addEventListener("click", flagIssue);
  $("#unknownAction").addEventListener("click", markCurrentUnknown);
  $("#zoomIn").addEventListener("click", () => setZoom(state.zoom + 0.15));
  $("#zoomOut").addEventListener("click", () => setZoom(state.zoom - 0.15));
  $("#zoomReset").addEventListener("click", () => setZoom(1));
  $("#dxfZoomIn").addEventListener("click", () => setDxfZoom(state.dxfZoom * 1.2));
  $("#dxfZoomOut").addEventListener("click", () => setDxfZoom(state.dxfZoom / 1.2));
  $("#dxfZoomReset").addEventListener("click", fitDxfView);
  $("#dxfViewAll").addEventListener("click", () => setDxfViewMode("all"));
  $("#dxfViewLayer").addEventListener("click", () => setDxfViewMode("layer"));
  $("#dxfCompareOriginal").addEventListener("click", () => setDxfCompareMode("original"));
  $("#dxfCompareAnnotated").addEventListener("click", () => setDxfCompareMode("annotated"));
  $("#dxfCompareWriteback").addEventListener("click", () => setDxfCompareMode("writeback"));
  $("#dxfBoxSelect").addEventListener("click", toggleDxfBoxSelect);
  $("#dxfClearSelection").addEventListener("click", clearDxfSelection);
  $("#dxfUndo").addEventListener("click", undoLastAnnotationChange);
  $("#keyboardHelp").addEventListener("click", () => $("#shortcutDialog").showModal());
  $("#closeShortcut").addEventListener("click", () => $("#shortcutDialog").close());
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z" && !event.shiftKey) {
      if (["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
      event.preventDefault();
      undoLastAnnotationChange();
      return;
    }
    if (["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
    if (event.key === "Enter") nextStep();
    if (event.key === "ArrowLeft") previousStep();
    if (event.key === "ArrowRight") nextStep();
    if (event.key.toLowerCase() === "f") flagIssue();
  });
}

function filteredCases() {
  return state.cases.filter((item) => {
    if (state.batchFilter !== "all" && caseBatch(item) !== state.batchFilter) return false;
    const haystack = [item.case_id, item.title, item.customer, item.style_name, item.fabric_text, item.craft_text].join(" ").toLowerCase();
    if (state.search && !haystack.includes(state.search)) return false;
    if (state.search) return true;
    if (state.stage === "manufacturing" && !item.has_dxf && !["all", "issues"].includes(state.queueFilter)) return false;
    if (state.queueFilter === "issues") return item.status === "needs_fix" || !item.has_image || (state.stage === "manufacturing" && !item.has_dxf);
    if (state.queueFilter === "completed") {
      return state.stage === "semantic"
        ? ["semantic_reviewed", "pattern_pending", "pattern_annotating", "pattern_reviewed", "ir_generated", "approved"].includes(item.status)
        : ["ir_generated", "approved"].includes(item.status);
    }
    if (state.queueFilter === "todo") {
      if (state.stage === "semantic") return !["semantic_reviewed", "approved"].includes(item.status);
      return !["pattern_reviewed", "ir_generated", "approved"].includes(item.status);
    }
    return true;
  });
}

function renderQueue() {
  const cases = filteredCases();
  const visibleCases = cases.slice(0, state.queueVisibleLimit);
  const batchCases = state.cases.filter((item) => state.batchFilter === "all" || caseBatch(item) === state.batchFilter);
  const done = batchCases.filter((item) => state.stage === "semantic"
    ? ["semantic_reviewed", "pattern_pending", "pattern_annotating", "pattern_reviewed", "ir_generated", "approved"].includes(item.status)
    : ["pattern_reviewed", "ir_generated", "approved"].includes(item.status)).length;
  $("#queueBatchLabel").textContent = state.batchFilter === "all" ? "全部任务" : `标注任务 ${state.batchFilter}`;
  $("#queueProgress").textContent = `${done} / ${batchCases.length}`;
  $("#queueProgressBar").style.width = `${batchCases.length ? Math.round(done / batchCases.length * 100) : 0}%`;
  $(".search-box").classList.toggle("has-value", Boolean(state.search));
  $("#searchResultState").textContent = state.search
    ? `跨全部状态找到 ${cases.length} 个结果${state.batchFilter === "all" ? "" : ` · 任务 ${state.batchFilter}`}`
    : `当前显示${state.batchFilter === "all" ? "全部批次" : `任务 ${state.batchFilter}`}；输入关键词可跨状态搜索`;
  $("#caseQueue").innerHTML = cases.length ? `${visibleCases.map(queueCard).join("")}
    ${cases.length > visibleCases.length ? `<button class="queue-load-more" type="button">继续加载（剩余 ${cases.length - visibleCases.length} 条）</button>` : ""}` : '<div class="queue-empty">没有符合条件的任务</div>';
  $$(".queue-card[data-case-id]").forEach((button) => button.addEventListener("click", () => selectCase(button.dataset.caseId)));
  $(".queue-load-more")?.addEventListener("click", () => { state.queueVisibleLimit += 50; renderQueue(); });
}

function queueCard(item) {
  const active = state.current?.case_id === item.case_id;
  const issue = item.status === "needs_fix" || !item.has_image || (state.stage === "manufacturing" && !item.has_dxf);
  const done = state.stage === "semantic" ? ["semantic_reviewed", "approved"].includes(item.status) : ["pattern_reviewed", "ir_generated", "approved"].includes(item.status);
  const action = issue ? "需要处理异常" : done ? "本阶段已完成" : state.stage === "semantic" ? "核对系统预填" : "核对制造字段";
  return `<button class="queue-card ${active ? "active" : ""}" data-case-id="${escapeHtml(item.case_id)}" type="button">
    <div class="queue-card-top"><span class="queue-case-id"><i class="batch-badge batch-${caseBatch(item)}">${caseBatch(item)}</i><strong>${escapeHtml(item.case_id)}</strong></span><span class="next-action ${issue ? "issue" : done ? "done" : ""}">${action}</span></div>
    <div class="queue-card-name">${escapeHtml(item.style_name || item.title || label(item.category))}</div>
    <div class="queue-assets"><span class="asset-icons"><b>图${item.has_image ? "✓" : "×"}</b><b class="${item.has_dxf ? "" : "missing"}">DXF${item.has_dxf ? "✓" : "×"}</b><b class="${item.has_et ? "" : "missing"}">ET${item.has_et ? "✓" : "×"}</b></span><span class="asset-icons">${escapeHtml(item.customer || "客户未填")}</span></div>
  </button>`;
}

function formatUploadTime(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function renderDxfUploadState() {
  const currentId = state.current?.case_id;
  const indexed = state.cases.find((item) => item.case_id === currentId) || {};
  const revision = state.current?.dxf_revision || (indexed.dxf_uploaded_at ? {
    uploaded_at: indexed.dxf_uploaded_at,
    uploaded_filename: indexed.dxf_upload_filename,
    sha256: indexed.dxf_upload_sha256,
  } : null);
  const button = $("#dxfUploadLogButton");
  button.classList.toggle("uploaded", Boolean(revision?.uploaded_at));
  $("#dxfUploadState").textContent = !currentId
    ? `上传记录 ${state.dxfUploadLog.length}`
    : revision?.uploaded_at
      ? `${currentId} 已上传 · ${formatUploadTime(revision.uploaded_at)}`
      : `${currentId} 未上传新 DXF`;
  button.title = revision?.uploaded_at
    ? `${revision.uploaded_filename || "DXF"}\nSHA-256: ${revision.sha256 || "读取记录查看"}`
    : "查看服务器 DXF 上传记录";
}

function renderDxfUploadLog() {
  $("#dxfUploadLogSummary").textContent = `服务器已记录 ${state.dxfUploadLog.length} 次 DXF 上传`;
  $("#dxfUploadLogList").innerHTML = state.dxfUploadLog.length ? state.dxfUploadLog.map((item) => `<div class="upload-log-row">
    <strong>${escapeHtml(item.case_id)}</strong>
    <div class="upload-log-row-main"><span>${escapeHtml(item.uploaded_filename)} → ${escapeHtml(item.stored_relative_path || "服务器案例目录")}</span><small>SHA-256 ${escapeHtml(item.sha256 || "—")}</small></div>
    <em>${escapeHtml(formatUploadTime(item.uploaded_at))}<br>${item.entity_count || 0} 实体 · ${item.replaced_existing_dxf ? "已替换" : "首次绑定"}</em>
  </div>`).join("") : '<div class="upload-log-empty">服务器还没有通过该入口上传的新 DXF。</div>';
  renderDxfUploadState();
}

async function loadDxfUploadLog(showError = true) {
  try {
    const result = await api("/api/dxf-uploads?limit=200");
    state.dxfUploadLog = result.uploads || [];
    renderDxfUploadLog();
  } catch (error) {
    if (showError) showToast(`读取 DXF 上传记录失败：${error.message}`);
    renderDxfUploadState();
  }
}

async function uploadReplacementDxfs(files) {
  const input = $("#uploadDxfInput");
  if (!files.length || state.uploadingDxf) return;
  const plans = [];
  const errors = [];
  const warnings = [];
  files.forEach((file) => {
    if (!file.name.toLowerCase().endsWith(".dxf")) {
      errors.push(`${file.name}：不是 DXF 文件`);
      return;
    }
    const matches = [...new Set((file.name.match(/C\d{5,}/gi) || []).map((value) => value.toUpperCase()))];
    if (matches.length !== 1) {
      errors.push(`${file.name}：文件名必须且只能包含一个 C 开头数字款号`);
      return;
    }
    const caseId = matches[0];
    const matchedCase = state.cases.find((item) => String(item.case_id).toUpperCase() === caseId);
    if (!matchedCase) {
      errors.push(`${file.name}：数据库中找不到 ${caseId}`);
      return;
    }
    if (!matchedCase.has_image) {
      errors.push(`${file.name}：${caseId} 没有可匹配的样衣图片`);
      return;
    }
    plans.push({ file, caseId });
  });
  if (!plans.length) {
    showToast(errors.join("；") || "没有可上传的 DXF");
    input.value = "";
    return;
  }
  const confirmed = window.confirm(`将上传 ${plans.length} 个 DXF，并按款号替换数据库中的旧 DXF：\n${plans.map((item) => `${item.caseId} ← ${item.file.name}`).join("\n")}\n\n原样衣图片会保留，旧 DXF 会进入服务器历史备份，旧制造标注会清空。`);
  if (!confirmed) {
    input.value = "";
    return;
  }
  state.uploadingDxf = true;
  $("#uploadDxfButton").disabled = true;
  const completed = [];
  for (let index = 0; index < plans.length; index += 1) {
    const plan = plans[index];
    try {
      setSaveState(`上传 DXF ${index + 1}/${plans.length}…`);
      const formData = new FormData();
      formData.append("dxf", plan.file, plan.file.name);
      const response = await fetch(caseApi(plan.caseId, "replace-dxf"), { method: "POST", body: formData });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload.ok) throw new Error(payload.message || payload.error || `HTTP ${response.status}`);
      completed.push({ caseId: plan.caseId, entityCount: payload.replacement?.entity_count || 0 });
      if (payload.persistence_warning) warnings.push(`${plan.caseId}：${payload.persistence_warning}`);
    } catch (error) {
      errors.push(`${plan.file.name}：${error.message}`);
    }
  }
  try {
    const caseResult = await api("/api/cases");
    state.cases = caseResult.cases || state.cases;
    await loadDxfUploadLog(false);
    renderQueue();
    const currentUploaded = completed.find((item) => item.caseId === state.current?.case_id);
    if (currentUploaded) await selectCase(currentUploaded.caseId);
  } catch (error) {
    errors.push(`刷新队列失败：${error.message}`);
  } finally {
    state.uploadingDxf = false;
    $("#uploadDxfButton").disabled = false;
    input.value = "";
  }
  setSaveState(completed.length ? `已替换 ${completed.length} 个 DXF` : "DXF 上传失败", completed.length ? "ok" : "bad");
  showToast(`${completed.length ? `已替换：${completed.map((item) => `${item.caseId}（${item.entityCount} 实体）`).join("、")}` : "没有文件替换成功"}${warnings.length ? `；提示：${warnings.join("；")}` : ""}${errors.length ? `；失败：${errors.join("；")}` : ""}`);
}

async function selectCase(caseId) {
  try {
    setSaveState("正在读取…");
    state.current = await api(caseApi(caseId));
    renderDxfUploadState();
    state.semanticStep = 0;
    state.pieceGroup = "neckline";
    state.pieceBranch = {};
    state.dxfReport = null;
    state.dxfSourceEntities = [];
    state.activeNotchRelationType = "";
    state.pendingNotchPair = null;
    state.annotationHistory = [];
    state.annotationSnapshot = JSON.stringify(state.current.annotations || {});
    updateUndoButton();
    state.writebackPreview = null;
    state.dxfViewMode = "layer";
    state.dxfCompareMode = "annotated";
    state.dxfAnnotationLevel = "atom";
    state.manufacturingRound = "foundation";
    if (isCompletionPoolView()) {
      state.manufacturingRound = "notch";
      state.dxfViewMode = "all";
      state.dxfCompareMode = "writeback";
      state.dxfActiveLayer = "4";
    }
    state.dxfDraft = { line_role: "cut_line", edge_semantic: "unknown", piece_role: "unknown", seam_allowance_mm: "", edge_chain_id: "", piece_instance_id: "", seam_pair_id: "", paired_chain_id: "" };
    state.dxfBoxSelect = false;
    state.dxfActiveLayer = null;
    state.dxfSelectedEntity = null;
    state.dxfSelectedEntities = [];
    state.focusedSeamCandidateId = "";
    state.dxfBaseViewBox = null;
    setSaveState("已同步", "ok");
    renderQueue();
    renderCurrent();
    if (state.stage === "manufacturing") {
      await loadDxfReport();
      if (isCompletionPoolView() && hasDxfFile(state.current)) {
        await loadDxfSvg(state.current.case_id);
        await loadCompletionWritebackResult();
      }
    }
  } catch (error) { showToast(`读取案例失败：${error.message}`); }
}

async function setStage(stage) {
  if (state.stage === stage) {
    updateManufacturingRoundStepper();
    return;
  }
  state.stage = stage;
  state.queueVisibleLimit = 50;
  document.body.classList.toggle("manufacturing-mode", stage === "manufacturing");
  $("#semanticStage")?.classList.toggle("active", stage === "semantic");
  $("#manufacturingStage")?.classList.toggle("active", stage === "manufacturing");
  updateManufacturingRoundStepper();
  renderQueue();
  if (stage === "manufacturing" && !hasDxfFile(state.current)) {
    const firstDxfCase = filteredCases().find((item) => item.has_dxf);
    if (firstDxfCase) {
      await selectCase(firstDxfCase.case_id);
      return;
    }
  }
  renderCurrent();
  if (stage === "manufacturing" && state.current) loadDxfReport();
}

function setManufacturingRound(roundKey, render = true) {
  const round = MANUFACTURING_ROUNDS.find((item) => item.key === roundKey);
  if (!round) return;
  state.manufacturingRound = round.key;
  state.dxfAnnotationLevel = round.level;
  if (round.key === "notch") {
    state.dxfDraft.line_role = "notch";
    state.dxfViewMode = "all";
    state.dxfActiveLayer = "4";
    state.activeNotchRelationType ||= notchRelationOptions()[0]?.id || "";
  } else if (round.key === "seam") {
    state.dxfViewMode = "layer";
    state.dxfActiveLayer = "8";
    state.pendingNotchPair = null;
  } else {
    state.pendingNotchPair = null;
  }
  state.dxfBoxSelect = false;
  state.dxfSelectedEntity = null;
  state.dxfSelectedEntities = [];
  updateUndoButton();
  state.focusedSeamCandidateId = "";
  updateManufacturingRoundStepper();
  if (render && state.stage === "manufacturing" && state.current) renderCurrent();
}

function manufacturingRoundCompletion() {
  const manufacturing = state.current?.annotations?.manufacturing || {};
  const labels = manufacturing.entity_labels || {};
  const layerCount = Object.keys(manufacturing.layer_annotations || {}).length;
  const pieceCount = (manufacturing.piece_candidates || []).length;
  const chainCount = (manufacturing.edge_chain_candidates || []).length;
  const acceptedSeams = (manufacturing.seam_pair_candidates || []).filter((item) => item.review === "accepted").length;
  const notchCount = Object.values(labels).filter((item) => item.line_role === "notch").length;
  const notchAssignments = (manufacturing.notch_assignments || []).length;
  const semanticReady = isFilled(state.current?.annotations?.sample?.category)
    && isFilled(state.current?.annotations?.sample?.target_gender)
    && isFilled(state.current?.annotations?.silhouette?.shape);
  const lineCount = Object.values(labels).filter((item) => item.line_role && item.line_role !== "unknown").length;
  return {
    foundation: semanticReady,
    edge: pieceCount > 0 || Object.values(labels).some((item) => item.piece_role && item.piece_role !== "unknown"),
    seam: layerCount > 0 || chainCount > 0 || lineCount > 0,
    notch: notchCount > 0 && notchAssignments >= notchCount,
  };
}

function updateManufacturingRoundStepper() {
  const completion = manufacturingRoundCompletion();
  $$('[data-top-manufacturing-round]').forEach((button) => {
    const key = button.dataset.topManufacturingRound;
    button.classList.toggle("active", state.stage === "manufacturing" && state.manufacturingRound === key);
    button.classList.toggle("complete", Boolean(completion[key]));
    button.disabled = isCompletionPoolView();
    button.setAttribute("aria-current", state.stage === "manufacturing" && state.manufacturingRound === key ? "step" : "false");
  });
}

function isCompletionPoolView() {
  return state.stage === "manufacturing"
    && state.queueFilter === "completed"
    && ["ir_generated", "approved"].includes(state.current?.status);
}

function renderCurrent() {
  if (isCompletionPoolView()) {
    state.manufacturingRound = "notch";
    state.dxfViewMode = "all";
    state.dxfCompareMode = "writeback";
  }
  updateManufacturingRoundStepper();
  const hasCase = Boolean(state.current);
  // 第 1 轮属于制造标注流程，但它的工作对象是样衣图与设计语义；
  // 只有第 2 轮开始才切换到 DXF 画布。
  const semanticView = !isCompletionPoolView() && (state.stage === "semantic" || (state.stage === "manufacturing" && state.manufacturingRound === "foundation"));
  $("#canvasEmpty").classList.toggle("hidden", hasCase);
  $("#semanticCanvas").classList.toggle("hidden", !hasCase || !semanticView);
  $("#manufacturingCanvas").classList.toggle("hidden", !hasCase || semanticView);
  if (!hasCase) return;
  if (semanticView) renderSemantic(); else renderManufacturing();
}

function renderSemantic() {
  const item = state.current;
  $("#canvasCaseTitle").textContent = item.title || item.case_id;
  $("#canvasCaseMeta").textContent = `${item.case_id} · ${item.collection_fields?.customer || "客户未填"}`;
  const image = firstPreviewImage(item);
  $("#garmentImage").classList.toggle("hidden", !image);
  $("#missingImage").classList.toggle("hidden", Boolean(image));
  if (image) $("#garmentImage").src = fileUrl(item.case_id, image);
  const sample = item.annotations?.sample || {};
  const scene = item.annotations?.scene || {};
  const style = item.annotations?.visual_style || {};
  const silhouette = item.annotations?.silhouette || {};
  const tags = [
    sample.category && `品类 · ${fieldValueLabel("category", sample.category)}`,
    sample.target_gender && sample.target_gender !== "unknown" && `性别 · ${fieldValueLabel("target_gender", sample.target_gender)}`,
    Array.isArray(scene.usage) && scene.usage.length && `场景 · ${scene.usage.map((value) => fieldValueLabel("usage", value)).join("、")}`,
    Array.isArray(style.style_tags) && style.style_tags.length && `风格 · ${style.style_tags.map((value) => fieldValueLabel("style_tags", value)).join("、")}`,
    silhouette.shape && silhouette.shape !== "unknown" && `廓形 · ${fieldValueLabel("shape", silhouette.shape)}`,
  ].filter(Boolean);
  const meta = $("#semanticPreviewMeta");
  if (meta) {
    meta.innerHTML = `<span class="semantic-ai-dot"></span><strong>VLM 预标注</strong>${tags.length ? tags.map((tag) => `<span class="semantic-tag">${escapeHtml(tag)}</span>`).join("") : `<span class="semantic-tag muted">等待预标注结果</span>`}`;
  }
  setZoom(1);
  renderSemanticDecision();
}

function renderSemanticDecision() {
  $(".decision-footer")?.classList.remove("hidden");
  const step = SEMANTIC_STEPS[state.semanticStep];
  setDecisionHeader("制造标注 · 第 1 轮", step.title, step.help, state.semanticStep + 1, SEMANTIC_STEPS.length);
  renderMicroSteps(SEMANTIC_STEPS, state.semanticStep, (index) => { state.semanticStep = index; renderSemanticDecision(); });
  const filled = step.fields.filter((path) => isFilled(getByPath(state.current.annotations, path))).length;
  const conflict = categoryConflict();
  $("#decisionBody").innerHTML = `
    <div class="ai-summary"><span>系统预填 ${filled} / ${step.fields.length} 项</span><span>自动保存</span></div>
    ${conflict ? `<div class="conflict-card"><strong>识别冲突</strong><br>${escapeHtml(conflict)}</div>` : ""}
    ${step.fields.map(renderSemanticField).join("")}
  `;
  $$(".choice[data-path]").forEach((button) => button.addEventListener("click", () => chooseSemanticValue(button)));
  updateFooter(state.semanticStep, SEMANTIC_STEPS.length);
  // 设计语义是四轮流程的第 1 轮，但内部仍需逐页核对字段。
  $("#previousStep").disabled = state.semanticStep === 0;
  $("#previousStep").textContent = "上一步";
  $("#nextStep").classList.remove("hidden");
  $("#finishStage").classList.add("hidden");
  $("#nextStep").innerHTML = state.semanticStep === SEMANTIC_STEPS.length - 1
    ? "完成本轮，进入裁片角色 <span>Enter</span>"
    : "确认并下一项 <span>Enter</span>";
  $("#unknownAction").textContent = "看不出来";
}

function renderSemanticField(path) {
  const [section, key] = path.split(".");
  const choices = state.schema?.fields?.[section]?.[key] || [];
  const current = getByPath(state.current.annotations, path, key === "processes" ? [] : "unknown");
  const multi = MULTI_VALUE_KEYS.has(key);
  return `<section class="field-group">
    <div class="field-group-title"><span>${label(key)}${multi ? "（可多选）" : ""}</span><span class="confidence">系统预填 · 请确认</span></div>
    <div class="choice-grid ${choices.length > 4 ? "three" : ""}">
      ${choices.map((choice) => {
        const selected = multi ? (current || []).includes(choice) : current === choice;
        return `<button class="choice ${selected ? "selected" : ""}" type="button" data-path="${path}" data-value="${choice}" data-multi="${multi}">${fieldValueLabel(key, choice)}</button>`;
      }).join("")}
    </div>
  </section>`;
}

function chooseSemanticValue(button) {
  const path = button.dataset.path;
  const value = button.dataset.value;
  if (button.dataset.multi === "true") {
    const current = new Set(getByPath(state.current.annotations, path, []));
    current.has(value) ? current.delete(value) : current.add(value);
    setByPath(state.current.annotations, path, [...current]);
  } else setByPath(state.current.annotations, path, value);
  scheduleSave();
  renderSemanticDecision();
}

function renderManufacturing() {
  const item = state.current;
  $("#dxfCaseTitle").textContent = item.title || item.case_id;
  $("#dxfCaseMeta").textContent = `${item.case_id} · 制造文件审核`;
  const hasDxf = hasDxfFile(item);
  $("#dxfPreview").classList.toggle("hidden", !hasDxf);
  $("#dxfSelectionInfo").classList.toggle("hidden", !hasDxf);
  $("#missingDxf").classList.toggle("hidden", hasDxf);
  if (hasDxf) loadDxfSvg(item.case_id);
  renderManufacturingDecision();
}

function dxfEntityRole(entity) {
  return [
    entity.line_role,
    entity.semantic?.line_role,
    entity.semantic?.line_type,
    entity.semantic?.role,
    entity.ai4m_role,
  ].find(Boolean) || "unknown";
}

function pointFromDxfEntity(entity) {
  const geometry = entity.geometry || {};
  const raw = geometry.center || entity.center || entity.position || geometry.points?.[0] || entity.points?.[0];
  if (!Array.isArray(raw)) return null;
  const x = Number(raw[0]);
  const y = Number(raw[1]);
  return Number.isFinite(x) && Number.isFinite(y) ? [x, y] : null;
}

function dxfEntityPointList(entity) {
  const geometry = entity.geometry || {};
  const points = geometry.points || entity.points || [];
  return points.map((point) => [Number(point[0]), Number(point[1])])
    .filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
}

function dxfEntitySpan(entity) {
  const points = dxfEntityPointList(entity);
  if (points.length < 2) return 0;
  let length = 0;
  for (let index = 0; index < points.length - 1; index += 1) {
    length += Math.hypot(points[index + 1][0] - points[index][0], points[index + 1][1] - points[index][1]);
  }
  return length;
}

function pointToLineDistance(point, start, end) {
  const dx = end[0] - start[0];
  const dy = end[1] - start[1];
  const lengthSq = dx * dx + dy * dy;
  if (!lengthSq) return Math.hypot(point[0] - start[0], point[1] - start[1]);
  const t = Math.max(0, Math.min(1, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / lengthSq));
  return Math.hypot(point[0] - start[0] - t * dx, point[1] - start[1] - t * dy);
}

function simplifyPointIndices(points, tolerance, offset = 0) {
  if (points.length <= 2) return [offset, offset + points.length - 1];
  let maxDistance = 0;
  let splitIndex = 0;
  for (let index = 1; index < points.length - 1; index += 1) {
    const distance = pointToLineDistance(points[index], points[0], points.at(-1));
    if (distance > maxDistance) { maxDistance = distance; splitIndex = index; }
  }
  if (maxDistance <= tolerance) return [offset, offset + points.length - 1];
  return [
    ...simplifyPointIndices(points.slice(0, splitIndex + 1), tolerance, offset).slice(0, -1),
    ...simplifyPointIndices(points.slice(splitIndex), tolerance, offset + splitIndex),
  ];
}

function dxfTurnDegrees(previous, current, next) {
  const ax = previous[0] - current[0];
  const ay = previous[1] - current[1];
  const bx = next[0] - current[0];
  const by = next[1] - current[1];
  const denominator = Math.hypot(ax, ay) * Math.hypot(bx, by);
  if (!denominator) return 0;
  const interior = Math.acos(Math.max(-1, Math.min(1, (ax * bx + ay * by) / denominator))) * 180 / Math.PI;
  return 180 - interior;
}

function splitDxfPolyline(points) {
  let clean = points.filter((point, index) => !index || Math.hypot(point[0] - points[index - 1][0], point[1] - points[index - 1][1]) > 1e-6);
  if (clean.length < 3) return [clean];
  const closed = Math.hypot(clean[0][0] - clean.at(-1)[0], clean[0][1] - clean.at(-1)[1]) < 1e-5;
  if (closed) clean = clean.slice(0, -1);
  if (clean.length < 3) return [[...clean, ...(closed ? [clean[0]] : [])]];
  const xs = clean.map(([x]) => x);
  const ys = clean.map(([, y]) => y);
  const diagonal = Math.max(Math.hypot(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)), 1);
  let simplifiedIndices;
  if (closed) {
    let farthest = 1;
    for (let index = 2; index < clean.length; index += 1) {
      if (Math.hypot(clean[index][0] - clean[0][0], clean[index][1] - clean[0][1]) > Math.hypot(clean[farthest][0] - clean[0][0], clean[farthest][1] - clean[0][1])) farthest = index;
    }
    const firstHalf = simplifyPointIndices(clean.slice(0, farthest + 1), diagonal * 0.004).slice(0, -1);
    const secondHalf = simplifyPointIndices([...clean.slice(farthest), clean[0]], diagonal * 0.004, farthest)
      .map((index) => index >= clean.length ? 0 : index);
    simplifiedIndices = [...new Set([...firstHalf, ...secondHalf])];
  } else {
    simplifiedIndices = simplifyPointIndices(clean, diagonal * 0.004);
  }
  let breakIndices = simplifiedIndices.filter((pointIndex, position) => {
    if (!closed && (pointIndex === 0 || pointIndex === clean.length - 1)) return true;
    const previousIndex = simplifiedIndices[(position - 1 + simplifiedIndices.length) % simplifiedIndices.length];
    const nextIndex = simplifiedIndices[(position + 1) % simplifiedIndices.length];
    return dxfTurnDegrees(clean[previousIndex], clean[pointIndex], clean[nextIndex]) > 28;
  });
  if (closed && breakIndices.length < 4) breakIndices = simplifiedIndices;
  breakIndices = [...new Set(breakIndices)].sort((a, b) => a - b);
  if ((!closed && breakIndices.length < 2) || (closed && breakIndices.length < 2)) return [[...clean, ...(closed ? [clean[0]] : [])]];
  const runs = [];
  if (closed) {
    breakIndices.forEach((startIndex, position) => {
      const endIndex = breakIndices[(position + 1) % breakIndices.length];
      runs.push(endIndex > startIndex ? clean.slice(startIndex, endIndex + 1) : [...clean.slice(startIndex), ...clean.slice(0, endIndex + 1)]);
    });
  } else {
    for (let index = 0; index < breakIndices.length - 1; index += 1) runs.push(clean.slice(breakIndices[index], breakIndices[index + 1] + 1));
  }
  return runs.filter((run) => run.length >= 2);
}

function buildSyntheticNotchPairs(entities) {
  const realLines = entities.filter((entity) => String(entity.entity_type || "").toUpperCase() !== "POINT" && dxfEntityPointList(entity).length >= 2);
  const rawPoints = entities
    .filter((entity) => String(entity.entity_type || "").toUpperCase() === "POINT")
    .filter((entity) => String(entity.layer || entity.dxf_layer || "") === "4" || /notch|刀口|剪口|对位/i.test(String(entity.layer || entity.dxf_layer || "")))
    .map((entity) => ({ entity, point: pointFromDxfEntity(entity) }))
    .filter((item) => item.point);
  if (!rawPoints.length) return [];
  const allPoints = [
    ...realLines.flatMap((entity) => dxfEntityPointList(entity)),
    ...rawPoints.map((item) => item.point),
  ];
  const xs = allPoints.map(([x]) => x);
  const ys = allPoints.map(([, y]) => y);
  const sceneSpan = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 1);
  const pairDistance = Math.max(sceneSpan * 0.006, 9);
  const used = new Set();
  const pairs = [];
  rawPoints.forEach((item, index) => {
    if (used.has(index)) return;
    let best = null;
    rawPoints.forEach((other, otherIndex) => {
      if (index === otherIndex || used.has(otherIndex)) return;
      if ((item.entity.layer || item.entity.dxf_layer || "0") !== (other.entity.layer || other.entity.dxf_layer || "0")) return;
      const parentA = item.entity.parent_handle || item.entity.insert_parent || "";
      const parentB = other.entity.parent_handle || other.entity.insert_parent || "";
      if (parentA && parentB && parentA !== parentB) return;
      const distance = Math.hypot(item.point[0] - other.point[0], item.point[1] - other.point[1]);
      if (distance > pairDistance) return;
      if (!best || distance < best.distance) best = { other, otherIndex, distance };
    });
    if (!best) return;
    used.add(index);
    used.add(best.otherIndex);
    const layer = item.entity.layer || item.entity.dxf_layer || "0";
    pairs.push({
      id: `notch_pair_${layer}_${pairs.length + 1}`,
      dxf_entity_id: `notch_pair_${layer}_${pairs.length + 1}`,
      layer,
      dxf_layer: layer,
      entity_type: "NOTCH_PAIR",
      line_role: "notch",
      edge_semantic: "unknown",
      piece_role: "unknown",
      source_entity_ids: [item.entity.id, best.other.entity.id].filter(Boolean),
      geometry: { points: [item.point, best.other.point] },
      synthetic: true,
    });
  });
  const shortMarks = realLines
    .filter((entity) => dxfEntityRole(entity) === "notch")
    .map((entity, index) => ({
      ...entity,
      id: entity.id || `notch_mark_${index + 1}`,
      dxf_entity_id: entity.dxf_entity_id || entity.id || `notch_mark_${index + 1}`,
      line_role: dxfEntityRole(entity),
      synthetic: false,
    }));
  return [...pairs, ...shortMarks].filter((entity) => dxfEntityRole(entity) === "notch");
}

async function loadDxfSvg(caseId) {
  const loadToken = ++state.dxfLoadToken;
  const preview = $("#dxfPreview");
  state.dxfActiveLayer = null;
  state.dxfSelectedEntity = null;
  state.dxfSelectedEntities = [];
  $("#dxfActiveLayerLabel").textContent = "正在读取 DXF 图层…";
  $("#dxfLayerPicker").innerHTML = '<span class="dxf-layer-status">图层加载中</span>';
  preview.innerHTML = '<div class="canvas-empty"><span>正在加载可标注 DXF…</span></div>';
  try {
    let source = "";
    let sourceMode = "static_svg";
    try {
      const entityPayload = await api(caseApi(caseId, "dxf-entities"));
      if (entityPayload?.entities?.length) {
        state.dxfSourceEntities = entityPayload.entities;
        source = buildDxfSvgFromEntities(entityPayload.entities, entityPayload.source || "autodl");
        sourceMode = entityPayload.source || "autodl";
      }
    } catch (error) {
      console.warn("DXF entity proxy failed, falling back to static SVG", error);
    }
    if (!source) {
      const response = await fetch(`/exports/${encodeURIComponent(caseId)}.svg?v=20260720-9`);
      if (!response.ok) throw new Error(response.statusText);
      source = await response.text();
    }
    if (state.current?.case_id !== caseId || state.dxfLoadToken !== loadToken) return;
    const documentSvg = new DOMParser().parseFromString(source, "image/svg+xml");
    documentSvg.querySelectorAll("script,foreignObject").forEach((node) => node.remove());
    const svg = document.importNode(documentSvg.documentElement, true);
    svg.dataset.sourceMode = sourceMode;
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    prepareDxfHitTargets(svg);
    preview.replaceChildren(svg);
    const selectable = [...svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-layer]')];
    const layerCounts = selectable.reduce((counts, element) => {
      const layer = element.dataset.dxfLayer;
      counts[layer] = (counts[layer] || 0) + 1;
      return counts;
    }, {});
    const layers = Object.keys(layerCounts).sort((a, b) => layerCounts[b] - layerCounts[a] || a.localeCompare(b, "zh-CN", { numeric: true }));
    state.dxfActiveLayer = state.manufacturingRound === "notch" && layers.includes("4")
      ? "4"
      : state.manufacturingRound === "seam" && layers.includes("8")
        ? "8"
      : layers.includes(svg.dataset.defaultLayer) ? svg.dataset.defaultLayer : layers[0] || null;
    if (!state.dxfActiveLayer) {
      $("#dxfActiveLayerLabel").textContent = "DXF 实体服务未连接";
      $("#dxfLayerPicker").innerHTML = '<span class="dxf-layer-status error">暂无可标注图层</span>';
      const notice = document.createElement("div");
      notice.className = "dxf-service-notice";
      notice.innerHTML = '<strong>当前仅加载了静态预览</strong><span>图层与实体数据没有返回，因此暂时不能点选。请恢复 DXF 服务后重试。</span><button type="button">重新加载图层</button>';
      notice.querySelector("button").addEventListener("click", () => loadDxfSvg(caseId));
      preview.appendChild(notice);
      updateDxfSelectionInfo();
      return;
    }
    bindDxfEntityClicks(preview, svg);
    bindDxfBoxSelection(preview, svg);
    applyDxfLayer();
    renderManufacturingDecision();
  } catch (error) {
    if (state.dxfLoadToken !== loadToken) return;
    preview.innerHTML = `<div class="canvas-empty"><strong>DXF 预览加载失败</strong><span>${escapeHtml(error.message)}</span></div>`;
  }
}

function buildDxfSvgFromEntities(entities, source = "autodl") {
  const syntheticNotches = buildSyntheticNotchPairs(entities);
  const drawable = entities.filter((entity) => {
    const type = String(entity.entity_type || "").toUpperCase();
    // POINT 是 CAD 控制点/采样点，TEXT 的插入坐标也不是可标注几何。
    // 唯一例外是图层 4 的 POINT，已在上方合并为成对 NOTCH_PAIR。
    if (["POINT", "TEXT", "MTEXT", "INSERT", "ATTRIB"].includes(type)) return false;
    const geometry = entity.geometry || {};
    return geometry.points?.length >= 2 || (geometry.center && geometry.radius);
  });
  const renderEntities = [...drawable, ...syntheticNotches];
  const points = renderEntities.flatMap((entity) => {
    const geometry = entity.geometry || {};
    if (geometry.points?.length) return geometry.points;
    const center = geometry.center;
    const radius = Number(geometry.radius) || 1;
    return center ? [[center[0] - radius, center[1] - radius], [center[0] + radius, center[1] + radius]] : [];
  }).filter(([x, y]) => Number.isFinite(Number(x)) && Number.isFinite(Number(y)));
  const xs = points.map(([x]) => Number(x));
  const ys = points.map(([, y]) => Number(y));
  const minX = xs.length ? Math.min(...xs) : 0;
  const maxX = xs.length ? Math.max(...xs) : 100;
  const minY = ys.length ? Math.min(...ys) : 0;
  const maxY = ys.length ? Math.max(...ys) : 100;
  const width = Math.max(maxX - minX, 1);
  const height = Math.max(maxY - minY, 1);
  const pad = Math.max(width, height) * 0.05;
  const colorByRole = {
    net_boundary: "#f59e0b",
    outer_contour: "#f59e0b",
    cut_line: "#38bdf8",
    seam_allowance: "#e5e7eb",
    stitch_line: "#a78bfa",
    construction: "#22c55e",
    internal_structure: "#22c55e",
    grainline: "#34d399",
    notch: "#f472b6",
    drill_hole: "#f472b6",
    text: "#94a3b8",
    unknown: "#16a34a",
  };
  const svg = [`<svg xmlns="http://www.w3.org/2000/svg" data-default-layer="" data-source="${escapeHtml(source)}" viewBox="${minX - pad} ${-maxY - pad} ${width + pad * 2} ${height + pad * 2}" fill="none" stroke-linecap="round" stroke-linejoin="round" shape-rendering="geometricPrecision">`,
    `<rect x="${minX - pad}" y="${-maxY - pad}" width="${width + pad * 2}" height="${height + pad * 2}" fill="#050505"/>`];
  renderEntities.forEach((entity) => {
    const sourceEntityId = String(entity.id || entity.dxf_entity_id || "");
    if (!sourceEntityId) return;
    const geometry = entity.geometry || {};
    const role = dxfEntityRole(entity);
    const stroke = colorByRole[role] || colorByRole.unknown;
    const layer = escapeHtml(entity.layer || entity.dxf_layer || "0");
    const sourceType = String(entity.entity_type || "UNKNOWN");
    const opacity = sourceType === "TEXT" || sourceType === "MTEXT" ? "0.35" : "0.88";
    const strokeWidth = sourceType === "NOTCH_PAIR" ? "1.7" : sourceType === "TEXT" || sourceType === "MTEXT" ? "0.35" : "0.55";
    const shapeMetadata = (id, type, shapeGeometry, segmentIndex = "") => {
      const sourceIds = [...new Set([sourceEntityId, ...(entity.source_entity_ids || [])])];
      return `id="${escapeHtml(id)}" data-dxf-entity-id="${escapeHtml(id)}" data-dxf-source-entity-id="${escapeHtml(sourceEntityId)}" data-dxf-segment-index="${segmentIndex}" data-dxf-layer="${layer}" data-dxf-entity-type="${escapeHtml(type)}" data-dxf-handle="${escapeHtml(entity.handle || "")}" data-dxf-parent-handle="${escapeHtml(entity.parent_handle || "")}" data-dxf-source-entity-ids="${escapeHtml(JSON.stringify(sourceIds))}" data-dxf-geometry="${escapeHtml(JSON.stringify(shapeGeometry))}" data-dxf-selectable="true"`;
    };
    if (geometry.points?.length >= 2) {
      if (geometry.points.length === 2) {
        const [[x1, y1], [x2, y2]] = geometry.points;
        svg.push(`<line ${shapeMetadata(sourceEntityId, sourceType, geometry)} x1="${Number(x1)}" y1="${-Number(y1)}" x2="${Number(x2)}" y2="${-Number(y2)}" stroke="${stroke}" stroke-width="${strokeWidth}" opacity="${opacity}" vector-effect="non-scaling-stroke"/>`);
      } else {
        splitDxfPolyline(geometry.points).forEach((segmentPoints, segmentIndex) => {
          const id = `${sourceEntityId}__seg_${String(segmentIndex + 1).padStart(2, "0")}`;
          const segmentGeometry = { points: segmentPoints };
          const pointsAttr = segmentPoints.map(([x, y]) => `${Number(x)},${-Number(y)}`).join(" ");
          svg.push(`<polyline ${shapeMetadata(id, "POLYLINE_SEGMENT", segmentGeometry, String(segmentIndex + 1))} points="${pointsAttr}" stroke="${stroke}" stroke-width="${strokeWidth}" opacity="${opacity}" vector-effect="non-scaling-stroke"/>`);
        });
      }
    } else if (geometry.center) {
      const [cx, cy] = geometry.center.map(Number);
      const radius = Math.max(Number(geometry.radius) || 1, 1);
      svg.push(`<circle ${shapeMetadata(sourceEntityId, sourceType, geometry)} cx="${cx}" cy="${-cy}" r="${radius}" stroke="${stroke}" stroke-width="${strokeWidth}" opacity="0.95" fill="none" vector-effect="non-scaling-stroke"/>`);
    }
  });
  svg.push("</svg>");
  return svg.join("\n");
}

function prepareDxfHitTargets(svg) {
  svg.querySelectorAll(".dxf-hit-target").forEach((node) => node.remove());
  const hitLayer = document.createElementNS("http://www.w3.org/2000/svg", "g");
  hitLayer.setAttribute("data-dxf-hit-layer", "true");
  [...svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-layer]')].forEach((source) => {
    const clone = source.cloneNode(false);
    const sourceId = source.dataset.dxfEntityId || source.id;
    clone.removeAttribute("id");
    clone.classList.add("dxf-hit-target");
    clone.dataset.dxfHitFor = sourceId;
    clone.dataset.dxfLayer = source.dataset.dxfLayer || "";
    clone.dataset.dxfEntityId = sourceId;
    clone.dataset.dxfEntityType = source.dataset.dxfEntityType || "";
    clone.dataset.dxfHandle = source.dataset.dxfHandle || "";
    clone.dataset.dxfParentHandle = source.dataset.dxfParentHandle || "";
    clone.dataset.dxfSelectable = "false";
    clone.removeAttribute("fill");
    hitLayer.appendChild(clone);
  });
  svg.appendChild(hitLayer);
}

function applyDxfLayer() {
  const svg = $("#dxfPreview svg");
  if (!svg || !state.dxfActiveLayer) return;
  const relationMode = state.manufacturingRound === "notch";
  const availableLayers = new Set([...svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-layer]')].map((element) => element.dataset.dxfLayer));
  if (relationMode && availableLayers.has("4")) {
    state.dxfActiveLayer = "4";
    state.dxfViewMode = "all";
  }
  svg.dataset.annotationLevel = state.dxfAnnotationLevel;
  const layers = new Map();
  svg.querySelectorAll("[data-dxf-layer]").forEach((element) => {
    const layer = element.dataset.dxfLayer;
    const selectable = element.dataset.dxfSelectable === "true";
    const hitTarget = Boolean(element.dataset.dxfHitFor);
    if (selectable) layers.set(layer, (layers.get(layer) || 0) + 1);
    const visibleForContext = (selectable || hitTarget) && (state.dxfViewMode === "all" || layer === state.dxfActiveLayer);
    const visible = visibleForContext && !(relationMode && hitTarget && layer !== state.dxfActiveLayer);
    element.dataset.dxfHidden = visible ? "false" : "true";
    element.classList.toggle("dxf-layer-muted", selectable && visible && state.dxfViewMode === "all" && layer !== state.dxfActiveLayer);
  });
  const sortedLayers = [...layers].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "zh-CN", { numeric: true }));
  if (state.manufacturingRound === "seam" && layers.has("7")) autoAnnotateGrainlineLayer(svg);
  $("#dxfLayerPicker").innerHTML = `<label for="dxfLayerSelect">图层</label><select id="dxfLayerSelect" aria-label="选择 DXF 图层" ${relationMode ? "disabled" : ""}>${sortedLayers.map(([layer, count]) => `<option value="${escapeHtml(layer)}" ${layer === state.dxfActiveLayer ? "selected" : ""}>${escapeHtml(layer)} · ${count} 条</option>`).join("")}</select>`;
  $("#dxfLayerSelect")?.addEventListener("change", (event) => {
    state.dxfActiveLayer = event.currentTarget.value;
    clearDxfSelection(false);
    applyDxfLayer();
    renderManufacturingDecision();
  });
  $("#dxfViewAll").classList.toggle("active", state.dxfViewMode === "all");
  $("#dxfViewLayer").classList.toggle("active", state.dxfViewMode === "layer");
  $("#dxfViewAll").disabled = relationMode;
  $("#dxfViewLayer").disabled = relationMode;
  $("#dxfBoxSelect").disabled = relationMode;
  $("#dxfBoxSelect").classList.toggle("active", state.dxfBoxSelect && !relationMode);
  ["Original", "Annotated", "Writeback"].forEach((name) => {
    $(`#dxfCompare${name}`).classList.toggle("active", state.dxfCompareMode === name.toLowerCase());
  });
  $("#dxfActiveLayerLabel").textContent = state.dxfViewMode === "all"
    ? `整体显示 · 标注图层 ${state.dxfActiveLayer}`
    : `当前仅显示图层 ${state.dxfActiveLayer}`;
  syncDxfSelectionClasses();
  applyDxfAnnotationStyles();
  updateDxfSelectionInfo();
  fitDxfView();
  renderNotchNumberOverlays();
}

function autoAnnotateGrainlineLayer(svg) {
  if (!state.current || !svg) return;
  const elements = [...svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-layer="7"]')];
  if (!elements.length) return;
  const labels = { ...getByPath(state.current.annotations, "manufacturing.entity_labels", {}) };
  let changed = false;
  elements.forEach((element) => {
    const id = element.dataset.dxfEntityId || element.id;
    if (!id) return;
    let geometry = {};
    try { geometry = JSON.parse(element.dataset.dxfGeometry || "{}"); } catch { geometry = {}; }
    const previous = labels[id] || {};
    if (previous.line_role === "grainline" && previous.edge_semantic === "grainline") return;
    labels[id] = {
      ...previous,
      dxf_entity_id: id,
      dxf_layer: "7",
      dxf_handle: element.dataset.dxfHandle || previous.dxf_handle || null,
      dxf_parent_handle: element.dataset.dxfParentHandle || previous.dxf_parent_handle || null,
      entity_type: element.dataset.dxfEntityType || previous.entity_type || "LINE",
      geometry,
      line_role: "grainline",
      edge_semantic: "grainline",
      writeback_layer: WRITEBACK_LAYERS.grainline,
      confidence: 1,
      review: "auto_approved",
      source: "layer_7_grainline_policy",
      reason: "图层7固定为纱向线",
    };
    changed = true;
  });
  if (!changed) return;
  setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  const annotations = { ...getByPath(state.current.annotations, "manufacturing.layer_annotations", {}) };
  annotations["7"] = {
    layer: "7",
    line_role: "grainline",
    confidence: 1,
    source: "layer_7_grainline_policy",
    task_mode: "line_semantics",
    input_entity_count: elements.length,
    inherited_entity_count: elements.length,
    reason: "图层7全部自动标为纱向线",
  };
  setByPath(state.current.annotations, "manufacturing.layer_annotations", annotations);
  scheduleSave();
}

function renderNotchNumberOverlays() {
  const svg = $("#dxfPreview svg");
  if (!svg) return;
  svg.querySelectorAll('[data-notch-number-layer="true"]').forEach((node) => node.remove());
  if (state.manufacturingRound !== "notch") return;
  const relationType = state.activeNotchRelationType || notchRelationOptions()[0]?.id;
  const relation = notchAlignmentRelations().find((item) => item.relation_type === relationType);
  const markers = (relation?.pairs || []).flatMap((pair) => [
    { id: pair.notch_a_id, number: pair.pair_index, pending: false },
    { id: pair.notch_b_id, number: pair.pair_index, pending: false },
  ]).filter((marker) => marker.id);
  if (state.pendingNotchPair?.relation_type === relationType) markers.push({ id: state.pendingNotchPair.notch_a_id, number: state.pendingNotchPair.pair_index, pending: true });
  if (!markers.length) return;
  const ns = "http://www.w3.org/2000/svg";
  const layer = document.createElementNS(ns, "g");
  layer.dataset.notchNumberLayer = "true";
  const viewBox = svg.viewBox?.baseVal;
  const radius = Math.max(Math.max(viewBox?.width || 100, viewBox?.height || 100) / 85, 5);
  markers.forEach((marker) => {
    const element = svg.querySelector(`[data-dxf-selectable="true"][data-dxf-entity-id="${CSS.escape(marker.id)}"]`);
    if (!element || element.dataset.dxfHidden === "true") return;
    let box;
    try { box = element.getBBox(); } catch { return; }
    const group = document.createElementNS(ns, "g");
    group.setAttribute("class", `notch-number-marker${marker.pending ? " pending" : ""}`);
    group.setAttribute("transform", `translate(${box.x + box.width / 2} ${box.y + box.height / 2})`);
    const circle = document.createElementNS(ns, "circle");
    circle.setAttribute("r", String(radius));
    const textNode = document.createElementNS(ns, "text");
    textNode.setAttribute("y", String(radius * 0.36));
    textNode.setAttribute("font-size", String(radius * 1.05));
    textNode.textContent = String(marker.number);
    group.append(circle, textNode);
    layer.appendChild(group);
  });
  svg.appendChild(layer);
}

function dxfLayerStats() {
  const svg = $("#dxfPreview svg");
  if (!svg) return [];
  const layers = new Map();
  svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-layer]').forEach((element) => {
    const layer = element.dataset.dxfLayer;
    layers.set(layer, (layers.get(layer) || 0) + 1);
  });
  return [...layers].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "zh-CN", { numeric: true }));
}

function nextUnannotatedDxfLayer(completedLayer) {
  const layerAnnotations = getByPath(state.current?.annotations, "manufacturing.layer_annotations", {});
  const orderedLayers = dxfLayerStats().map(([layer]) => layer);
  const candidates = orderedLayers.filter((layer) => layer !== completedLayer && !layerAnnotations[layer]);
  if (!candidates.length) return "";
  const completedIndex = orderedLayers.indexOf(completedLayer);
  return candidates.find((layer) => orderedLayers.indexOf(layer) > completedIndex) || candidates[0];
}

function fitDxfView() {
  const svg = $("#dxfPreview svg");
  if (!svg || !state.dxfActiveLayer) return;
  const elements = [...svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-hidden="false"]')];
  const boxes = elements.map((element) => { try { return element.getBBox(); } catch { return null; } }).filter((box) => box && (box.width || box.height));
  if (!boxes.length) return;
  const minX = Math.min(...boxes.map((box) => box.x));
  const minY = Math.min(...boxes.map((box) => box.y));
  const maxX = Math.max(...boxes.map((box) => box.x + box.width));
  const maxY = Math.max(...boxes.map((box) => box.y + box.height));
  const width = Math.max(maxX - minX, 1);
  const height = Math.max(maxY - minY, 1);
  const pad = Math.max(width, height) * 0.015;
  state.dxfBaseViewBox = [minX - pad, minY - pad, width + pad * 2, height + pad * 2];
  state.dxfZoom = 1;
  svg.setAttribute("viewBox", state.dxfBaseViewBox.join(" "));
}

function setDxfZoom(nextZoom) {
  const svg = $("#dxfPreview svg");
  if (!svg || !state.dxfBaseViewBox) return;
  state.dxfZoom = Math.min(5, Math.max(0.6, nextZoom));
  const [x, y, width, height] = state.dxfBaseViewBox;
  const nextWidth = width / state.dxfZoom;
  const nextHeight = height / state.dxfZoom;
  svg.setAttribute("viewBox", `${x + (width - nextWidth) / 2} ${y + (height - nextHeight) / 2} ${nextWidth} ${nextHeight}`);
}

function bindDxfEntityClicks(preview, svg) {
  const selectFromPointer = (event) => {
    if (event.type === "pointerdown" && event.button !== 0) return;
    if (event.type === "pointerdown" && state.dxfBoxSelect) return;
    if (event.type === "click" && state.dxfPointerSelected) { state.dxfPointerSelected = false; return; }
    if (state.dxfIgnoreClick) { state.dxfIgnoreClick = false; return; }
    const hit = event.target.closest?.('[data-dxf-hit-for], [data-dxf-selectable="true"]');
    const element = nearestDxfElementFromEvent(svg, event) || getDxfSourceElement(hit);
    if (!element || element.dataset.dxfHidden === "true") return;
    if (state.manufacturingRound === "notch" && element.dataset.dxfLayer !== "4") return;
    if (state.dxfViewMode === "all" && element.dataset.dxfLayer !== state.dxfActiveLayer) {
      state.dxfActiveLayer = element.dataset.dxfLayer;
      applyDxfLayer();
    }
    selectDxfElements([element], event.shiftKey);
    if (event.type === "pointerdown") state.dxfPointerSelected = true;
  };
  preview.addEventListener("pointerdown", selectFromPointer);
  preview.addEventListener("click", selectFromPointer);
}

function bindDxfBoxSelection(preview, svg) {
  let start = null;
  let box = null;
  preview.addEventListener("pointerdown", (event) => {
    if (!state.dxfBoxSelect || event.button !== 0) return;
    const rect = preview.getBoundingClientRect();
    start = { x: event.clientX, y: event.clientY, left: rect.left, top: rect.top, additive: event.shiftKey };
  });
  preview.addEventListener("pointermove", (event) => {
    if (!start) return;
    const dragged = Math.abs(event.clientX - start.x) > 4 || Math.abs(event.clientY - start.y) > 4;
    if (!dragged) return;
    if (!box) {
      box = document.createElement("div");
      box.className = "dxf-selection-box";
      preview.appendChild(box);
      preview.setPointerCapture?.(event.pointerId);
    }
    const left = Math.min(start.x, event.clientX);
    const top = Math.min(start.y, event.clientY);
    box.style.left = `${left - start.left}px`;
    box.style.top = `${top - start.top}px`;
    box.style.width = `${Math.abs(event.clientX - start.x)}px`;
    box.style.height = `${Math.abs(event.clientY - start.y)}px`;
    event.preventDefault();
  });
  preview.addEventListener("pointerup", (event) => {
    if (!start) return;
    if (!box) {
      start = null;
      return;
    }
    const selectionRect = {
      left: Math.min(start.x, event.clientX), right: Math.max(start.x, event.clientX),
      top: Math.min(start.y, event.clientY), bottom: Math.max(start.y, event.clientY),
    };
    const dragged = selectionRect.right - selectionRect.left > 4 || selectionRect.bottom - selectionRect.top > 4;
    box.remove();
    box = null;
    if (dragged) {
      const selector = state.dxfViewMode === "all"
        ? '[data-dxf-selectable="true"][data-dxf-hidden="false"]'
        : `[data-dxf-selectable="true"][data-dxf-layer="${CSS.escape(state.dxfActiveLayer)}"][data-dxf-hidden="false"]`;
      const elements = [...svg.querySelectorAll(selector)]
        .filter((element) => state.manufacturingRound !== "notch" || element.dataset.dxfLayer === "4")
        .filter((element) => rectsIntersect(selectionRect, element.getBoundingClientRect()));
      selectDxfElements(elements, start.additive);
      state.dxfIgnoreClick = true;
      showToast(elements.length ? `已框选 ${elements.length} 条图元` : "框选范围内没有可标线条");
    }
    start = null;
  });
  preview.addEventListener("pointercancel", () => {
    box?.remove();
    box = null;
    start = null;
  });
}

function rectsIntersect(a, b) {
  return a.left <= b.right && a.right >= b.left && a.top <= b.bottom && a.bottom >= b.top;
}

function nearestDxfElementFromEvent(svg, event) {
  const point = svgPointFromEvent(svg, event);
  if (!point) return null;
  const rect = svg.getBoundingClientRect();
  const viewBox = svg.viewBox?.baseVal;
  const unitPerPx = viewBox && rect.width && rect.height ? Math.max(viewBox.width / rect.width, viewBox.height / rect.height) : 1;
  const threshold = unitPerPx * 24;
  let best = null;
  [...svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-hidden="false"]')]
    .filter((element) => state.manufacturingRound !== "notch" || element.dataset.dxfLayer === "4")
    .forEach((element) => {
    const distance = distanceToDxfElement(point, element);
    if (Number.isFinite(distance) && (!best || distance < best.distance)) best = { element, distance };
  });
  return best && best.distance <= threshold ? best.element : null;
}

function svgPointFromEvent(svg, event) {
  const matrix = svg.getScreenCTM?.();
  if (!matrix) return null;
  const point = svg.createSVGPoint();
  point.x = event.clientX;
  point.y = event.clientY;
  return point.matrixTransform(matrix.inverse());
}

function renderedPointsForElement(element) {
  const tag = element.tagName.toLowerCase();
  if (element.hasAttribute("points")) {
    return element.getAttribute("points").trim().split(/\s+/)
      .map((pair) => pair.split(",").map(Number))
      .filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
  }
  if (tag === "line") {
    return [
      [Number(element.getAttribute("x1")), Number(element.getAttribute("y1"))],
      [Number(element.getAttribute("x2")), Number(element.getAttribute("y2"))],
    ].filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
  }
  if (tag === "circle") {
    const cx = Number(element.getAttribute("cx"));
    const cy = Number(element.getAttribute("cy"));
    return Number.isFinite(cx) && Number.isFinite(cy) ? [[cx, cy]] : [];
  }
  return [];
}

function distanceToDxfElement(point, element) {
  if (element.tagName.toLowerCase() === "circle") {
    const cx = Number(element.getAttribute("cx"));
    const cy = Number(element.getAttribute("cy"));
    const radius = Number(element.getAttribute("r")) || 0;
    if (!Number.isFinite(cx) || !Number.isFinite(cy)) return Infinity;
    return Math.abs(Math.hypot(point.x - cx, point.y - cy) - radius);
  }
  const points = renderedPointsForElement(element);
  if (points.length === 1) return Math.hypot(point.x - points[0][0], point.y - points[0][1]);
  if (points.length < 2) return Infinity;
  let best = Infinity;
  for (let index = 0; index < points.length - 1; index += 1) {
    best = Math.min(best, distanceToSegment(point, points[index], points[index + 1]));
  }
  return best;
}

function distanceToSegment(point, a, b) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const lengthSq = dx * dx + dy * dy;
  if (!lengthSq) return Math.hypot(point.x - a[0], point.y - a[1]);
  const t = Math.max(0, Math.min(1, ((point.x - a[0]) * dx + (point.y - a[1]) * dy) / lengthSq));
  return Math.hypot(point.x - (a[0] + t * dx), point.y - (a[1] + t * dy));
}

function selectDxfElements(elements, additive = false) {
  if (state.manufacturingRound === "edge") {
    const sourceIds = new Set(elements.map((element) => element.dataset.dxfSourceEntityId || element.dataset.dxfEntityId || element.id));
    const svg = $("#dxfPreview svg");
    elements = [...svg.querySelectorAll('[data-dxf-selectable="true"][data-dxf-hidden="false"]')]
      .filter((element) => sourceIds.has(element.dataset.dxfSourceEntityId || element.dataset.dxfEntityId || element.id));
  }
  const selected = new Map(additive ? state.dxfSelectedEntities.map((entity) => [entity.id, entity]) : []);
  elements.forEach((element) => {
    const entity = dxfEntityFromElement(element);
    if (additive && selected.has(entity.id)) selected.delete(entity.id);
    else selected.set(entity.id, entity);
  });
  state.dxfSelectedEntities = [...selected.values()];
  state.dxfSelectedEntity = state.dxfSelectedEntities.at(-1) || null;
  const labels = getByPath(state.current?.annotations || {}, "manufacturing.entity_labels", {});
  const first = state.dxfSelectedEntity
    ? labels[state.dxfSelectedEntity.id] || labels[state.dxfSelectedEntity.source_entity_ids?.[0]]
    : null;
  state.dxfDraft = {
    line_role: first?.line_role || "cut_line",
    edge_semantic: first?.edge_semantic || "unknown",
    piece_role: first?.piece_role || "unknown",
    seam_allowance_mm: first?.seam_allowance_mm ?? "",
    edge_chain_id: first?.edge_chain_id || "",
    piece_instance_id: first?.piece_instance_id || "",
    seam_pair_id: first?.seam_pair_id || "",
    paired_chain_id: first?.paired_chain_id || "",
  };
  if (state.manufacturingRound === "notch" && state.dxfSelectedEntities.length === 1 && !additive) {
    recordNotchAlignmentPoint(state.dxfSelectedEntity);
  }
  syncDxfSelectionClasses();
  updateDxfSelectionInfo();
  renderManufacturingDecision();
}

async function setDxfCompareMode(mode) {
  state.dxfCompareMode = mode;
  ["Original", "Annotated", "Writeback"].forEach((name) => {
    $(`#dxfCompare${name}`).classList.toggle("active", mode === name.toLowerCase());
  });
  if (mode === "writeback") {
    if (!state.writebackPreview) await generateWritebackPreview();
    if (state.writebackPreview?.reparsed?.entities?.length) {
      const preview = $("#dxfPreview");
      preview.innerHTML = buildDxfSvgFromEntities(
        [...state.dxfSourceEntities, ...state.writebackPreview.reparsed.entities],
        "writeback_reparsed",
      );
      const svg = preview.querySelector("svg");
      prepareDxfHitTargets(svg);
      applyDxfLayer();
      fitDxfView();
    }
  } else if (state.current) {
    await loadDxfSvg(state.current.case_id);
  }
  applyDxfAnnotationStyles();
  renderManufacturingDecision();
}

function applyDxfAnnotationStyles() {
  const svg = $("#dxfPreview svg");
  if (!svg) return;
  const labels = getByPath(state.current?.annotations || {}, "manufacturing.entity_labels", {});
  svg.dataset.compareMode = state.dxfCompareMode;
  svg.querySelectorAll('[data-dxf-selectable="true"]').forEach((element) => {
    const item = labels[element.dataset.dxfEntityId || element.id] || labels[element.dataset.dxfSourceEntityId];
    element.dataset.ai4mRole = state.dxfCompareMode === "original" ? "" : (item?.line_role || "");
    element.dataset.ai4mEdgeRole = state.dxfCompareMode === "original" ? "" : (item?.edge_semantic || "");
    element.dataset.ai4mAnnotated = state.dxfCompareMode !== "original" && item?.review === "approved" ? "true" : "false";
    element.classList.toggle("dxf-writeback-unlabeled", state.dxfCompareMode === "writeback" && !item);
    element.classList.remove("dxf-seam-focus-a", "dxf-seam-focus-b");
  });
  applyFocusedSeamHighlight();
}

function applyFocusedSeamHighlight() {
  const svg = $("#dxfPreview svg");
  if (!svg) return;
  svg.querySelectorAll('[data-dxf-selectable="true"]').forEach((element) => element.classList.remove("dxf-seam-focus-a", "dxf-seam-focus-b"));
  const manufacturing = getByPath(state.current?.annotations || {}, "manufacturing", {});
  const candidate = (manufacturing.seam_pair_candidates || []).find((item) => item.id === state.focusedSeamCandidateId);
  if (!candidate) return;
  const [chainA, chainB] = candidate.chain_ids || [];
  Object.values(manufacturing.entity_labels || {}).forEach((label) => {
    if (![chainA, chainB].includes(label.edge_chain_id)) return;
    const element = svg.querySelector(`[data-dxf-selectable="true"][data-dxf-entity-id="${CSS.escape(label.dxf_entity_id)}"]`);
    if (!element) return;
    element.classList.add(label.edge_chain_id === chainA ? "dxf-seam-focus-a" : "dxf-seam-focus-b");
  });
}

function syncDxfSelectionClasses() {
  const svg = $("#dxfPreview svg");
  if (!svg) return;
  const ids = new Set(state.dxfSelectedEntities.map((entity) => entity.id));
  svg.querySelectorAll('[data-dxf-selectable="true"]').forEach((element) => {
    element.classList.toggle("dxf-entity-selected", ids.has(element.dataset.dxfEntityId || element.id));
  });
}

function clearDxfSelection(render = true) {
  state.dxfSelectedEntity = null;
  state.dxfSelectedEntities = [];
  syncDxfSelectionClasses();
  updateDxfSelectionInfo();
  if (render && state.stage === "manufacturing") renderManufacturingDecision();
}

function setDxfViewMode(mode) {
  state.dxfViewMode = mode === "all" ? "all" : "layer";
  clearDxfSelection(false);
  applyDxfLayer();
  renderManufacturingDecision();
}

function toggleDxfBoxSelect() {
  if (state.manufacturingRound === "notch") return;
  state.dxfBoxSelect = !state.dxfBoxSelect;
  $("#dxfBoxSelect").classList.toggle("active", state.dxfBoxSelect);
  $("#dxfBoxSelect").setAttribute("aria-pressed", String(state.dxfBoxSelect));
  $("#dxfPreview").classList.toggle("box-selecting", state.dxfBoxSelect);
  updateDxfSelectionInfo();
  showToast(state.dxfBoxSelect ? "框选已开启：拖动选择，Shift 可追加" : "框选已关闭");
}

function dxfEntityFromElement(element) {
  element = getDxfSourceElement(element) || element;
  const type = element.dataset.dxfEntityType || element.tagName.toUpperCase();
  let geometry = {};
  if (element.dataset.dxfGeometry) {
    try { geometry = JSON.parse(element.dataset.dxfGeometry); } catch { geometry = {}; }
  }
  if (!Object.keys(geometry).length && element.hasAttribute("points")) {
    geometry.points = element.getAttribute("points").trim().split(/\s+/).map((pair) => pair.split(",").map(Number)).map(([x, y]) => [x, -y]);
  } else if (!Object.keys(geometry).length && element.tagName.toLowerCase() === "line") {
    geometry.points = [[Number(element.getAttribute("x1")), -Number(element.getAttribute("y1"))], [Number(element.getAttribute("x2")), -Number(element.getAttribute("y2"))]];
  } else if (!Object.keys(geometry).length && element.tagName.toLowerCase() === "circle") {
    geometry.center = [Number(element.getAttribute("cx")), -Number(element.getAttribute("cy"))];
    geometry.radius = Number(element.getAttribute("r"));
  }
  let sourceEntityIds = [];
  if (element.dataset.dxfSourceEntityIds) {
    try { sourceEntityIds = JSON.parse(element.dataset.dxfSourceEntityIds); } catch { sourceEntityIds = []; }
  }
  const sourceEntityId = element.dataset.dxfSourceEntityId || element.dataset.dxfEntityId || element.id;
  if (sourceEntityId && !sourceEntityIds.includes(sourceEntityId)) sourceEntityIds.unshift(sourceEntityId);
  return { id: element.dataset.dxfEntityId || element.id, layer: element.dataset.dxfLayer, handle: element.dataset.dxfHandle || "", parent_handle: element.dataset.dxfParentHandle || "", source_entity_ids: sourceEntityIds, entity_type: type, geometry };
}

function getDxfSourceElement(element) {
  if (!element) return null;
  if (!element.dataset?.dxfHitFor) return element;
  const svg = element.ownerSVGElement;
  return svg?.querySelector(`[data-dxf-selectable="true"][data-dxf-entity-id="${CSS.escape(element.dataset.dxfHitFor)}"]`) || null;
}

function updateDxfSelectionInfo() {
  const count = state.dxfSelectedEntities.length;
  const entity = state.dxfSelectedEntity;
  $("#dxfClearSelection").disabled = count === 0;
  $("#dxfSelectionInfo").textContent = count > 1
    ? `已选 ${count} 条 · 标注图层 ${state.dxfActiveLayer} · 将批量应用同一语义${state.dxfBoxSelect ? " · Shift 追加" : ""}`
    : entity
      ? `已选 ${entity.id} · 图层 ${entity.layer} · ${entity.entity_type === "NOTCH_PAIR" ? "刀口标记" : entity.entity_type === "POLYLINE_SEGMENT" ? "独立线段" : "DXF 线"}`
      : `${state.dxfViewMode === "all" ? "整体视图" : `图层 ${state.dxfActiveLayer || "—"}`} · ${state.dxfBoxSelect ? "拖动框选线条，Shift 可追加" : "点击线条选择 DXF 实体"}`;
}

function renderManufacturingDecision() {
  const completionView = isCompletionPoolView();
  $(".decision-footer")?.classList.toggle("hidden", completionView);
  if (completionView) {
    $("#microStepLabel").textContent = "完成池";
    $("#decisionTitle").textContent = "回写结果";
    $("#decisionHelp").textContent = "Pattern IR、回写 DXF 与重解析校验结果";
    $("#stepCounter").textContent = "已完成";
    $("#microSteps").innerHTML = "";
    $("#decisionBody").innerHTML = renderCompletionWritebackResult();
    bindManufacturingActions();
    updateManufacturingRoundStepper();
    return;
  }
  const index = Math.max(0, MANUFACTURING_ROUNDS.findIndex((round) => round.key === state.manufacturingRound));
  const round = MANUFACTURING_ROUNDS[index];
  setDecisionHeader(`制造标注 · 第 ${index + 1} 轮`, round.title, "", index + 1, MANUFACTURING_ROUNDS.length);
  $("#microSteps").innerHTML = "";
  $("#decisionBody").innerHTML = renderPieceTaxonomy();
  bindManufacturingActions();
  updateManufacturingRoundStepper();
  updateFooter(index, MANUFACTURING_ROUNDS.length);
  $("#unknownAction").textContent = "跳过本轮";
}

function renderCompletionWritebackResult() {
  const manufacturing = getByPath(state.current?.annotations || {}, "manufacturing", {});
  const test = manufacturing.completion_writeback_test || {};
  const preview = state.writebackPreview;
  const qa = preview?.qa || test.qa || {};
  const ir = preview?.ir || {};
  const processSheet = preview?.process_sheet;
  const artifact = preview?.artifact || {};
  const writtenLayers = qa.labels?.written_by_layer || {};
  const alignments = manufacturing.notch_alignment_relations || [];
  const passed = test.passed !== false && Boolean(test.passed || preview?.ok);
  const testedAt = test.tested_at ? new Date(test.tested_at).toLocaleString("zh-CN") : "等待读取历史结果";
  const relationOptions = notchRelationOptions();
  const relationRows = alignments.map((relation) => {
    const name = relationOptions.find((item) => item.id === relation.relation_type)?.label || relation.display_name || relation.relation_type;
    const pairs = relation.pairs || [];
    const singles = pairs.filter((pair) => !pair.notch_b_id).length;
    return `<div><span>${escapeHtml(name)}</span><strong>${pairs.length} 组${singles ? ` · ${singles} 个单点` : ""}</strong></div>`;
  }).join("");
  const layerRows = Object.entries(writtenLayers).sort(([a], [b]) => a.localeCompare(b)).map(([layer, count]) => `<div><span>${escapeHtml(layer)}</span><strong>${count}</strong></div>`).join("");
  const processStatusText = { confirmed: "IR 已确认", inferred_from_ir: "按 IR 推导", pending: "待补关系", required: "必检" };
  const processRows = (processSheet?.operations || []).map((operation) => `<div class="process-sheet-row ${escapeHtml(operation.status)}">
    <div class="process-sheet-sequence"><i>${operation.sequence}</i><span>${escapeHtml(operation.code)}</span></div>
    <div class="process-sheet-main"><strong>${escapeHtml(operation.part)} · ${escapeHtml(operation.operation)}</strong><span>${escapeHtml(operation.requirement)}</span><small>${escapeHtml(operation.equipment)} · 质检：${escapeHtml(operation.quality_standard)}</small></div>
    <em>${escapeHtml(processStatusText[operation.status] || operation.status)}</em>
  </div>`).join("");
  const artifactSize = artifact.byte_size ? `${(artifact.byte_size / 1024).toFixed(1)} KB` : "读取中";
  const artifactHash = artifact.sha256 || "正在计算文件指纹…";
  return `<section class="completion-result ${passed ? "passed" : "failed"}">
    <div class="completion-result-head"><i>${passed ? "✓" : "!"}</i><div><strong>${passed ? "回写校验已通过" : "回写结果需要检查"}</strong><span>${escapeHtml(testedAt)} · ${escapeHtml(state.current.case_id)}</span></div></div>
    <div class="completion-result-metrics">
      <div><span>源几何</span><strong>${qa.geometry?.source_geometry_preserved ? "已保留" : "待检查"}</strong></div>
      <div><span>回写实体</span><strong>${preview?.reparsed?.ai4m_entity_count ?? test.reparsed_ai4m_entity_count ?? 0}</strong></div>
      <div><span>裁片</span><strong>${ir.piece_instances?.length ?? qa.pieces?.count ?? 0}</strong></div>
      <div><span>缝合关系</span><strong>${ir.seam_relations?.length ?? qa.seams?.count ?? alignments.length}</strong></div>
    </div>
    <div class="completion-result-section"><div class="completion-section-title"><strong>Pattern IR</strong><span>${preview ? "已读取完整结果" : "正在读取完整结果…"}</span></div>
      <div class="completion-ir-grid">
        <div><span>原子实体</span><strong>${ir.atomic_entities?.length ?? Object.keys(manufacturing.entity_labels || {}).length}</strong></div>
        <div><span>裁片实例</span><strong>${ir.piece_instances?.length ?? (manufacturing.piece_candidates || []).length}</strong></div>
        <div><span>连续边链</span><strong>${ir.edge_chains?.length ?? (manufacturing.edge_chain_candidates || []).length}</strong></div>
        <div><span>刀口</span><strong>${ir.notches?.length ?? Object.values(manufacturing.entity_labels || {}).filter((item) => item.line_role === "notch").length}</strong></div>
        <div><span>刀口对位</span><strong>${ir.notch_alignment_relations?.length ?? alignments.length}</strong></div>
        <div><span>失败标签</span><strong>${qa.labels?.failed_count ?? test.failed_label_count ?? 0}</strong></div>
      </div>
    </div>
    <div class="completion-result-section"><div class="completion-section-title"><strong>IR → DXF 回写结果</strong><span>重解析 ${preview?.reparsed?.entity_count ?? test.reparsed_entity_count ?? 0} 个实体</span></div>
      <div class="writeback-proof"><strong>真实 DXF 产物 · ${escapeHtml(artifact.file_name || `${state.current.case_id}.annotated.dxf`)}</strong><span>由 <code>${escapeHtml(artifact.generated_by || "writebackDxf")}</code> 按需生成 ${escapeHtml(artifactSize)}；当前画布来自该 DXF Buffer 的重解析结果，不是前端模拟线。</span><dl><div><dt>SHA-256</dt><dd>${escapeHtml(artifactHash)}</dd></div><div><dt>源 / 重解析实体</dt><dd>${artifact.source_entity_count ?? "—"} / ${artifact.reparsed_entity_count ?? "—"}</dd></div><div><dt>AI4M 图层</dt><dd>${artifact.ai4m_layer_count ?? "—"} 层 · ${artifact.ai4m_entity_count ?? "—"} 实体</dd></div></dl></div>
      <div class="completion-layer-list">${layerRows || '<span class="completion-empty">正在读取回写图层…</span>'}</div>
    </div>
    <div class="completion-result-section process-sheet-section"><div class="completion-section-title"><strong>制造工艺单</strong><span>${processSheet ? `${processSheet.summary?.operation_count || 0} 道工序 · ${processSheet.summary?.pending_count || 0} 项待补` : "正在由 IR 生成…"}</span></div>
      <div class="process-sheet-list">${processRows || '<span class="completion-empty">正在生成制造工艺单…</span>'}</div>
    </div>
    <div class="completion-result-section"><div class="completion-section-title"><strong>关系写回</strong><span>${alignments.length} 类</span></div>
      <div class="completion-relation-list">${relationRows || '<span class="completion-empty">本任务没有已保存的刀口关系</span>'}</div>
    </div>
    <div class="completion-downloads"><button id="exportPatternIr" type="button">下载 Pattern IR</button><button id="writebackDxf" class="primary-action" type="button">下载回写 DXF</button><button id="downloadProcessSheet" class="process-sheet-download" type="button">下载制造工艺单</button></div>
  </section>`;
}

async function loadCompletionWritebackResult() {
  if (!state.current || !isCompletionPoolView()) return;
  try {
    setSaveState("正在读取回写结果…");
    state.writebackPreview = await api(caseApi(state.current.case_id, "writeback-preview"));
    await setDxfCompareMode("writeback");
    setSaveState("回写结果可用", "ok");
  } catch (error) {
    setSaveState("历史结果读取失败", "bad");
    showToast(`回写结果读取失败：${error.message}`);
    renderManufacturingDecision();
  }
}

function renderPieceTaxonomy() {
  const entityLabels = getByPath(state.current.annotations, "manufacturing.entity_labels", {});
  if (state.manufacturingRound === "notch") return renderNotchRelationOnly();
  const layerAnnotation = getByPath(state.current.annotations, "manufacturing.layer_annotations", {})[state.dxfActiveLayer];
  const pieceCandidates = getByPath(state.current.annotations, "manufacturing.piece_candidates", [])
    .filter((piece) => piece.boundary_role && (piece.source_layer === state.dxfActiveLayer || piece.source_entity_ids?.some((id) => entityLabels[id]?.dxf_layer === state.dxfActiveLayer)));
  const edgeChainCandidates = getByPath(state.current.annotations, "manufacturing.edge_chain_candidates", [])
    .filter((chain) => chain.source_layer === state.dxfActiveLayer || chain.source_entity_ids?.some((id) => entityLabels[id]?.dxf_layer === state.dxfActiveLayer));
  const containmentAssignments = getByPath(state.current.annotations, "manufacturing.containment_assignments", [])
    .filter((item) => item.source_layer === state.dxfActiveLayer || entityLabels[item.dxf_entity_id]?.dxf_layer === state.dxfActiveLayer);
  const notchAssignments = getByPath(state.current.annotations, "manufacturing.notch_assignments", []);
  const seamPairCandidates = getByPath(state.current.annotations, "manufacturing.seam_pair_candidates", []);
  const notchAwareSeamCandidates = seamPairCandidates.filter((pair) => pair.notch_priority || pair.notch_count || pair.review === "accepted");
  const visibleSeamCandidates = state.manufacturingRound === "notch" && notchAwareSeamCandidates.length ? notchAwareSeamCandidates : seamPairCandidates;
  const writebackQa = computeWritebackQa();
  const writebackIterations = getByPath(state.current.annotations, "manufacturing.writeback_iterations", []);
  const feedbackSummary = summarizeWritebackFeedback(writebackIterations);
  const tuning = automationTuning();
  const writebackLayers = computeWritebackLayerReadiness();
  const writebackPreview = state.writebackPreview;
  const lastWriteback = writebackIterations.at?.(-1);
  const selectedEntities = state.dxfSelectedEntities;
  const labeledCount = Object.keys(entityLabels).length;
  const activeLayerEntries = Object.values(entityLabels).filter((item) => String(item.dxf_layer ?? "") === String(state.dxfActiveLayer ?? ""));
  const genericContourRoles = new Set(["pattern_boundary", "net_boundary", "cut_line"]);
  const effectiveSemanticRole = (item) => {
    const lineRole = item?.line_role || "unknown";
    if (lineRole === "construction" && ["construction_vertical", "construction_horizontal"].includes(item?.edge_semantic)) return item.edge_semantic;
    if (lineRole !== "unknown" && !genericContourRoles.has(lineRole)) return lineRole;
    const edgeRole = item?.edge_semantic || "unknown";
    return edgeRole !== "unknown" && !genericContourRoles.has(edgeRole) ? edgeRole : "unknown";
  };
  const relevantLayerEntries = activeLayerEntries.filter((item) => state.manufacturingRound === "edge"
    ? item.piece_role && item.piece_role !== "unknown"
    : effectiveSemanticRole(item) !== "unknown");
  const scopedVlmCount = relevantLayerEntries.filter((item) => /vlm|qwen|autodl/i.test(item.source || "")).length;
  const scopedHumanCount = relevantLayerEntries.length - scopedVlmCount;
  const scopedRoleSummary = Object.entries(relevantLayerEntries.reduce((counts, item) => {
    const role = state.manufacturingRound === "edge" ? item.piece_role : effectiveSemanticRole(item);
    counts[role] = (counts[role] || 0) + 1;
    return counts;
  }, {})).map(([role, count]) => {
    const roleText = state.manufacturingRound === "edge"
      ? pieceRoleOptions().find(([value]) => value === role)?.[1] || label(role)
      : lineRoleLabel(role);
    return `${roleText} ${count}`;
  }).join(" · ");
  const activeLayerEntityTotal = $("#dxfPreview svg")?.querySelectorAll(`[data-dxf-selectable="true"][data-dxf-layer="${CSS.escape(String(state.dxfActiveLayer || ""))}"]`).length || 0;
  const pendingEntityCount = Math.max(0, activeLayerEntityTotal - relevantLayerEntries.length);
  const allPieceRoleCount = Object.values(entityLabels).filter((item) => item.piece_role && item.piece_role !== "unknown").length;
  const allLineRoleCount = Object.values(entityLabels).filter((item) => item.line_role && item.line_role !== "unknown" && item.line_role !== "notch").length;
  const alignmentPairCount = notchAlignmentRelations().reduce((count, relation) => count + (relation.pairs?.length || 0), 0);
  const draft = state.dxfDraft;
  const roleCounts = Object.values(entityLabels).reduce((counts, item) => {
    if (item.line_role) counts[item.line_role] = (counts[item.line_role] || 0) + 1;
    return counts;
  }, {});
  const selectedLabel = selectedEntities.length === 1 ? entityLabels[selectedEntities[0].id] : null;
  const selectedSavedRole = selectedLabel?.review === "approved" && selectedLabel?.line_role && selectedLabel.line_role !== "unknown"
    ? (selectedLabel.line_role === "construction" && selectedLabel.edge_semantic ? selectedLabel.edge_semantic : selectedLabel.line_role) : "";
  const targetLayer = WRITEBACK_LAYERS[draft.line_role] || "AI4M_ANNOTATION";
  const handle = selectedEntities[0]?.handle || selectedEntities[0]?.parent_handle || "无独立 handle（使用父级引用）";
  const writebackOpen = state.dxfCompareMode === "writeback";
  const currentRound = MANUFACTURING_ROUNDS.find((round) => round.key === state.manufacturingRound) || MANUFACTURING_ROUNDS[0];
  const notchCount = roleCounts.notch || 0;
  const selectedNotchCount = selectedEntities.filter((entity) => entityLabels[entity.id]?.line_role === "notch" || draft.line_role === "notch").length;
  const relationOptions = notchRelationOptions();
  const alignmentRelations = notchAlignmentRelations();
  const activeRelationType = state.activeNotchRelationType || relationOptions[0]?.id || "";
  const activeRelationOption = relationOptions.find((item) => item.id === activeRelationType) || relationOptions[0];
  const activeAlignment = alignmentRelations.find((item) => item.relation_type === activeRelationType);
  const edgeChainButtons = edgeChainCandidates.slice(0, 10).map((chain) => `<button type="button" data-assign-notch-chain="${escapeHtml(chain.id)}">${escapeHtml(label(chain.edge_semantic || "unknown"))}<small>${escapeHtml(chain.id)}</small></button>`).join("");
  const objectFeedbackStatus = (type, objectId) => lastWriteback?.object_feedback?.find((item) => item.type === type && item.object_id === objectId)?.status || "";
  const objectFeedbackActions = (type, objectId) => lastWriteback ? `<div class="object-feedback-actions">${[["ok", "没问题"], ["wrong", "有误"]].map(([status, text]) => `<button type="button" class="${objectFeedbackStatus(type, objectId) === status ? "active" : ""}" data-object-feedback-type="${type}" data-object-feedback-id="${escapeHtml(objectId)}" data-object-feedback-status="${status}">${text}</button>`).join("")}</div>` : "";
  const vlmFinished = Boolean(layerAnnotation || scopedVlmCount);
  const vlmStateClass = state.vlmRunning ? "running" : vlmFinished ? "done" : "pending";
  const vlmLayerScope = `图层 ${state.dxfActiveLayer || "—"} · ${layerAnnotation?.input_entity_count || activeLayerEntityTotal} 条`;
  const vlmStateText = state.vlmRunning ? `VLM 正在标注 · ${vlmLayerScope}` : vlmFinished ? `VLM 已完成 · ${vlmLayerScope}` : `VLM 尚未标注 · ${vlmLayerScope}`;
  const vlmActionText = state.vlmRunning ? "标注中…" : vlmFinished ? "重新标注" : "开始标注";
  const statusCard = `<div class="annotation-status-card ${vlmStateClass}">
      <div class="annotation-status-head">
        <div class="annotation-status-state"><i></i><span>${vlmStateText}</span></div>
        <button id="runVlmLayerPreannotation" type="button" ${state.dxfActiveLayer && !state.vlmRunning ? "" : "disabled"}>${vlmActionText}</button>
      </div>
      <div class="annotation-status-facts">
        <div><span>已标注</span><strong>${escapeHtml(scopedRoleSummary || "暂无标注")}</strong></div>
        <div class="pending ${pendingEntityCount === 0 && activeLayerEntityTotal ? "complete" : ""}"><span>待标</span><strong>${pendingEntityCount}</strong></div>
      </div>
    </div>`;
  const edgeCards = edgeChainCandidates.length ? `<div class="edge-chain-candidate-card"><strong>已拆出 ${edgeChainCandidates.length} 条候选边链</strong>${edgeChainCandidates.slice(0, 8).map((chain) => `<div class="object-feedback-row"><span>${escapeHtml(chain.id)} · ${escapeHtml(label(chain.edge_semantic || "unknown"))} · ${chain.source_entity_ids?.length || 0} 条线</span>${objectFeedbackActions("edge_chain", chain.id)}</div>`).join("")}<small>本轮建议框选净样线：前领口 / 后领口 / 袖窿 / 肩缝 / 侧缝 / 袖山。系统已粗分，人工只改明显错误。</small></div>` : `<div class="warning-card compact-card"><strong>还没有边链候选</strong><br>先在净样线或裁剪线层运行 VLM；或框选一组线手工填“线链 ID”。</div>`;
  const seamCards = visibleSeamCandidates.length ? `<div class="seam-candidate-card"><strong>${notchAwareSeamCandidates.length ? `刀口优先 ${notchAwareSeamCandidates.length} 条 / 全部 ${seamPairCandidates.length} 条` : `自动生成 ${seamPairCandidates.length} 条缝合候选`}</strong>${visibleSeamCandidates.slice(0, 8).map((pair) => `<div class="seam-candidate-row ${state.focusedSeamCandidateId === pair.id ? "focused" : ""}"><span>${pair.notch_priority ? "✂︎ " : ""}${escapeHtml(pair.id)} · ${escapeHtml(label(pair.edge_semantic || "unknown"))} · ${Math.round((pair.confidence || 0) * 100)}% · ${escapeHtml(pair.review === "accepted" ? "已接受" : pair.review === "rejected" ? "已忽略" : "待确认")}</span><div><button type="button" data-focus-seam="${escapeHtml(pair.id)}">${state.focusedSeamCandidateId === pair.id ? "取消查看" : "查看"}</button><button type="button" data-accept-seam="${escapeHtml(pair.id)}" ${pair.review === "accepted" ? "disabled" : ""}>接受</button>${pair.review === "accepted" ? `<button type="button" data-clear-seam="${escapeHtml(pair.id)}">撤销</button>` : `<button type="button" data-reject-seam="${escapeHtml(pair.id)}" ${pair.review === "rejected" ? "disabled" : ""}>忽略</button>`}${objectFeedbackActions("seam_pair", pair.id)}</div></div>`).join("")}<small>第三轮人只重点确认有刀口/对位标记的关系；无刀口的边长相似候选先低优先级保留。</small></div>` : `<div class="warning-card compact-card"><strong>还没有刀口驱动的缝合候选</strong><br>请先对刀口层运行 VLM，或在净样边链上标注刀口/对位实体。</div>`;
  const alignmentWorkflow = `<div class="notch-alignment-workflow">
    <strong>1. 选择需要标注的对位关系</strong>
    <span>系统已按 ${escapeHtml(label(garmentCategoryKey()))} 列出常见缝合关系。选择关系后，依次点击两块裁片上互相对应的刀口。</span>
    <div class="notch-relation-options">${relationOptions.map((item) => {
      const relation = alignmentRelations.find((candidate) => candidate.relation_type === item.id);
      return `<button type="button" class="${item.id === activeRelationType ? "active" : ""}" data-notch-relation-type="${escapeHtml(item.id)}"><b>${escapeHtml(item.label)}</b><small>${escapeHtml(item.side_a)} ↔ ${escapeHtml(item.side_b)}</small><em>${relation?.pairs?.length || 0} 组</em></button>`;
    }).join("")}</div>
    <div class="notch-pair-instruction"><strong>2. ${escapeHtml(activeRelationOption?.label || "选择关系")}</strong><span>${state.pendingNotchPair?.relation_type === activeRelationType ? `已标记 ${state.pendingNotchPair.pair_index}A：${escapeHtml(state.pendingNotchPair.notch_a_id)}，请点击另一块裁片上的 ${state.pendingNotchPair.pair_index}B。` : `请先点击 ${escapeHtml(activeRelationOption?.side_a || "第一块裁片")}上的刀口，再点击 ${escapeHtml(activeRelationOption?.side_b || "第二块裁片")}上的对应刀口。`}</span></div>
    <div class="notch-pair-list">${(activeAlignment?.pairs || []).map((pair) => `<div><i>${pair.pair_index}</i><span>${escapeHtml(pair.notch_a_id)} ↔ ${escapeHtml(pair.notch_b_id)}</span><button type="button" data-remove-notch-pair="${escapeHtml(activeRelationType)}" data-notch-pair-index="${pair.pair_index}">删除</button></div>`).join("") || "<small>还没有完成的编号对位。</small>"}</div>
  </div>`;
  const notchCard = `<div class="notch-round-card"><strong>刀口 / 对位关系</strong><span>当前已识别 ${notchCount} 条刀口实体，已吸附 ${notchAssignments.length} 条到边链；第三轮缝合会优先展示这些关系。</span>${notchAssignments.slice(0, 8).map((item) => `<div class="object-feedback-row"><span>${escapeHtml(item.dxf_entity_id)} → ${escapeHtml(item.edge_chain_id)} · ${escapeHtml(label(item.edge_semantic || "unknown"))} · ${item.source === "human_notch_edge_override" ? "人工" : `${Math.round((item.confidence || 0) * 100)}%`}</span>${objectFeedbackActions("notch_assignment", item.id || `${item.dxf_entity_id}_on_${item.edge_chain_id}`)}</div>`).join("")}<div class="notch-override-panel"><b>人工纠错</b><small>${selectedNotchCount ? `已选 ${selectedNotchCount} 条刀口，点击下方边链即可覆盖吸附。` : "先在 DXF 中点选/框选刀口线，再点目标边链。"}</small><div>${edgeChainButtons || "<em>还没有边链候选，请先完成第 2 轮。</em>"}</div></div><small>建议流程：切到刀口层 → VLM 预标注为“刀口” → 检查自动吸附的边链是否正确 → 必要时人工覆盖 → 再到第三轮确认缝合关系。</small></div>`;
  const selectionCard = "";
  const designEditor = `<div class="vlm-result-card"><strong>设计语义来自第 1 阶段图片标注</strong><span>${escapeHtml(label(state.current.annotations?.sample?.category))} · ${escapeHtml(label(state.current.annotations?.sample?.target_gender))} · ${escapeHtml(label(state.current.annotations?.silhouette?.shape))}</span><small>这一轮用于先把品类定准；第 2、3 轮会按 ${escapeHtml(label(garmentCategoryKey()))} 自动切换裁片和线条 taxonomy。</small></div>`;
  const pieceEditor = `${selectionCard}
    <section class="field-group"><div class="field-group-title"><span>裁片角色</span><span class="confidence">${escapeHtml(label(garmentCategoryKey()))}</span></div>
      <div class="choice-grid three compact-choice-grid">${pieceRoleOptions().map(([value, text]) => `<button class="choice ${draft.piece_role === value ? "selected manufacturing-choice" : ""}" type="button" data-piece-role="${value}" ${selectedEntities.length ? "" : "disabled"}>${text}</button>`).join("")}</div>
      <div class="parameter-grid"><label><span>版片实例 ID</span><input id="pieceInstanceId" value="${escapeHtml(draft.piece_instance_id)}" placeholder="例：front_body_01" ${selectedEntities.length ? "" : "disabled"}></label><label><span>缝份 mm</span><input id="seamAllowanceMm" type="number" min="0" step="0.1" value="${escapeHtml(draft.seam_allowance_mm)}" placeholder="例：10" ${selectedEntities.length ? "" : "disabled"}></label></div>
    </section>
    <button id="applyGeometryAnnotation" class="apply-annotation" type="button" ${selectedEntities.length ? "" : "disabled"}>应用裁片角色到 ${selectedEntities.length || 0} 个实体</button>`;
  const structureLayer = String(state.dxfActiveLayer) === "11";
  const grainlineLayer = String(state.dxfActiveLayer) === "7";
  const fixedPolicyLayer = structureLayer || grainlineLayer;
  const lineEditor = `${selectionCard}
    <div class="line-save-state ${fixedPolicyLayer || selectedSavedRole ? "saved" : "pending"}"><i>${fixedPolicyLayer || selectedSavedRole ? "✓" : "!"}</i><div><strong>${grainlineLayer ? "图层 7 已自动标注为纱向线" : structureLayer ? "图层 11 已自动标注为结构线" : selectedSavedRole ? `已保存：${escapeHtml(lineRoleLabel(selectedSavedRole))}` : "当前线尚未人工标注"}</strong><span>${grainlineLayer ? "图层 7 的全部线条统一写入纱向，无需人工逐条处理。" : structureLayer ? "竖线自动写入纵向结构线，横线自动写入横向结构线，无需人工逐条处理。" : selectedEntities.length ? "点击下面任一角色后立即保存；再选择其他线时，本线标注仍会保留。" : "请先在左侧点击一根线。"}</span></div></div>
    <section class="field-group"><div class="field-group-title"><span>${grainlineLayer ? "纱向线（图层 7）" : structureLayer ? "结构线方向（图层 11）" : "每条线的角色"}</span><span class="confidence">${escapeHtml(label(garmentCategoryKey()))}</span></div>
      ${fixedPolicyLayer ? `<div class="structure-auto-note">自动规则：${grainlineLayer ? "图层 7 的全部实体统一为纱向线。" : "图层 11 的全部实体均为结构线，系统依据几何主方向完成纵向 / 横向细分。"}</div>` : `<div class="choice-grid three line-role-grid">${visibleLineRoleOptions().map(([value, text]) => {
        const baseRole = value.startsWith("construction_") ? "construction" : value;
        return `<button class="choice ${draft.line_role === value || draft.edge_semantic === value ? "selected manufacturing-choice" : ""}" type="button" data-line-role="${baseRole}" data-edge-semantic="${value}" ${selectedEntities.length ? "" : "disabled"}>${text}</button>`;
      }).join("")}</div>`}
    </section>`;
  const notchEditor = `${selectionCard}<button id="applyGeometryAnnotation" class="apply-annotation" type="button" ${selectedEntities.length ? "" : "disabled"}>将选中 ${selectedEntities.length || 0} 个标记设为刀口</button>`;
  const roundEditor = state.manufacturingRound === "foundation" ? designEditor : state.manufacturingRound === "edge" ? pieceEditor : state.manufacturingRound === "seam" ? lineEditor : state.manufacturingRound === "notch" ? notchEditor : "";
  const scopedProgress = `<div class="annotation-progress compact-progress scoped-progress"><span><strong>${relevantLayerEntries.length}</strong> 当前层已标</span><span>${scopedHumanCount} 人工</span><span>${scopedVlmCount} VLM</span><span>${Math.max(0, activeLayerEntityTotal - relevantLayerEntries.length)} 待标</span></div>
    <div class="annotation-scope-note">仅统计当前第 ${state.manufacturingRound === "edge" ? "2" : "3"} 轮、图层 ${escapeHtml(state.dxfActiveLayer || "—")}。${scopedRoleSummary ? `当前层类型：${escapeHtml(scopedRoleSummary)}。` : "当前层还没有有效标注。"}其他轮次未混入：裁片角色 ${allPieceRoleCount} 条 · 线条角色 ${allLineRoleCount} 条 · 刀口对位 ${alignmentPairCount} 组。</div>`;
  return `${state.manufacturingRound === "edge" ? statusCard : ""}
    ${state.manufacturingRound === "seam" ? statusCard : ""}
    ${state.manufacturingRound === "notch" ? `${alignmentWorkflow}${statusCard}${seamCards}${notchCard}` : ""}
    ${state.manufacturingRound === "notch" && writebackQa.entity_count ? `<div class="writeback-qa-card ${writebackQa.status}"><strong>回写准备度：${escapeHtml(writebackQa.title)}</strong><span>${writebackQa.entity_count} 实体 · ${writebackQa.piece_count} 裁片 · ${writebackQa.edge_chain_count} 边链 · ${writebackQa.accepted_seam_count} 缝合</span></div>` : ""}
    ${state.manufacturingRound === "notch" && lastWriteback ? `<div class="writeback-iteration-card"><strong>最近回写：${escapeHtml(new Date(lastWriteback.created_at).toLocaleString("zh-CN"))}</strong><span>${lastWriteback.notch_assignment_count || 0} 个刀口吸附 · ${lastWriteback.seam_pair_candidate_count || 0} 条缝合候选</span><div class="writeback-feedback-actions">${[["opened_ok", "能打开"], ["geometry_wrong", "几何错"], ["seam_wrong", "缝合错"], ["layer_wrong", "图层错"]].map(([value, text]) => `<button type="button" class="${lastWriteback.feedback?.status === value ? "active" : ""}" data-writeback-feedback="${value}">${text}</button>`).join("")}</div></div>` : ""}
    ${roundEditor}
    ${state.manufacturingRound === "notch" && writebackPreview ? `<div class="writeback-qa-card ${writebackPreview.qa?.geometry?.source_geometry_preserved ? "ok" : "warn"}"><strong>回写预览可用</strong><span>重解析 ${writebackPreview.reparsed?.entity_count || 0} 个实体 · AI4M ${writebackPreview.reparsed?.ai4m_entity_count || 0} 个 · 裁片 ${writebackPreview.qa?.pieces?.count || 0} · 刀口 ${writebackPreview.qa?.notches?.count || 0} · 缝合 ${writebackPreview.qa?.seams?.count || 0}</span></div>` : ""}
    ${state.manufacturingRound === "notch" && labeledCount ? `<div class="artifact-actions"><button id="generateWritebackPreview" class="primary-action" type="button">生成 IR 与回写预览</button><button id="exportPatternIr" type="button">下载 IR</button><button id="writebackDxf" type="button">下载回写 DXF</button></div>` : ""}
    ${state.manufacturingRound === "notch" ? `<details class="writeback-check" ${writebackOpen ? "open" : ""}><summary>回写检查 <span>${labeledCount ? "可生成" : "等待标注"}</span></summary>
      <div class="writeback-map"><div><span>原 DXF 引用</span><strong>${escapeHtml(handle)}</strong></div><b>→</b><div><span>IR 实体</span><strong>${escapeHtml(selectedEntities[0]?.id || "等待选择")}</strong></div><b>→</b><div><span>目标图层</span><strong>${escapeHtml(targetLayer)}</strong></div></div>
      <div class="writeback-layer-plan">${writebackLayers.map((item) => `<div class="writeback-layer-row ${item.status}"><i>${item.status === "ok" ? "✓" : item.status === "warn" ? "!" : "×"}</i><div><strong>${escapeHtml(item.phase)} · ${escapeHtml(item.title)}</strong><span>${escapeHtml(item.layer)}</span><small>${escapeHtml(item.detail)}</small></div><button type="button" data-go-writeback-round="${escapeHtml(item.round)}">去处理</button></div>`).join("")}</div>
      <div class="check-list compact-checks"><div class="check-row ${selectedEntities.length ? "done" : ""}"><i>${selectedEntities.length ? "✓" : "!"}</i><span>源几何引用</span></div><div class="check-row ${draft.line_role ? "done" : ""}"><i>${draft.line_role ? "✓" : "!"}</i><span>制造线角色</span></div><div class="check-row ${draft.edge_chain_id ? "done" : ""}"><i>${draft.edge_chain_id ? "✓" : "!"}</i><span>连续边线链（领口等建议填写）</span></div></div>
    </details>` : ""}`;
}

function lineRoleLabel(value) {
  const options = [...LINE_ROLES, ...Object.values(LINE_ROLES_BY_CATEGORY).flat(), ...Object.values(SEMANTIC_LINE_ROLE_EXTRAS).flat()];
  return options.find(([candidate]) => candidate === value)?.[1] || "未标注";
}

function garmentCategoryKey() {
  const raw = String(state.current?.annotations?.sample?.category || state.current?.category || "").trim().toLowerCase();
  const title = `${state.current?.title || ""} ${state.current?.collection_fields?.style_name || ""}`;
  // 先按结构化品类精确匹配，避免 "tshirt" 被 /shirt/ 误判成衬衫。
  if (["hoodie", "sweatshirt"].includes(raw)) return "hoodie";
  if (["shirt", "blouse"].includes(raw)) return "shirt";
  if (["tshirt", "t-shirt", "tee", "polo"].includes(raw)) return "tshirt";
  if (/卫衣|hoodie|sweatshirt/i.test(title)) return "hoodie";
  if (/T恤|T-shirt|tee|POLO/i.test(title)) return "tshirt";
  if (/衬衫|\bshirt\b|blouse/i.test(title)) return "shirt";
  return "tshirt";
}

function pieceRoleOptions() {
  return PIECE_ROLES_BY_CATEGORY[garmentCategoryKey()] || PIECE_ROLES;
}

function lineRoleOptions() {
  const category = garmentCategoryKey();
  return LINE_ROLES_BY_CATEGORY[category] || LINE_ROLES;
}

function visibleLineRoleOptions() {
  if (String(state.dxfActiveLayer) === "11") return [["construction_vertical", "纵向结构线"], ["construction_horizontal", "横向结构线"]];
  return lineRoleOptions();
}

function notchRelationOptions() {
  return NOTCH_RELATIONS_BY_CATEGORY[garmentCategoryKey()] || NOTCH_RELATIONS_BY_CATEGORY.tshirt;
}

function notchAlignmentRelations() {
  return getByPath(state.current?.annotations || {}, "manufacturing.notch_alignment_relations", []);
}

function renderNotchRelationOnly() {
  const options = notchRelationOptions();
  const relations = notchAlignmentRelations();
  const activeType = state.activeNotchRelationType || options[0]?.id || "";
  const pendingPoint = state.pendingNotchPair?.relation_type === activeType ? state.pendingNotchPair : null;
  return `<div class="notch-relation-only-wrap"><div class="notch-relation-options relation-only">${options.map((item) => {
    const relation = relations.find((candidate) => candidate.relation_type === item.id);
    const pending = state.pendingNotchPair?.relation_type === item.id ? ` · 等待 ${state.pendingNotchPair.pair_index}B` : "";
    const singleCount = (relation?.pairs || []).filter((pair) => !pair.notch_b_id).length;
    return `<button type="button" class="${item.id === activeType ? "active" : ""}" data-notch-relation-type="${escapeHtml(item.id)}"><b>${escapeHtml(item.label)}</b><small>${escapeHtml(item.side_a)} ${item.allow_single ? "· 可单点" : `↔ ${escapeHtml(item.side_b)}`}${pending}</small><em>${relation?.pairs?.length || 0}${singleCount ? ` / 单${singleCount}` : ""}</em></button>`;
  }).join("")}</div>${pendingPoint ? `<div class="pending-notch-single"><span>已选第 ${pendingPoint.pair_index} 个点：${escapeHtml(pendingPoint.notch_a_id)}</span><div><button id="savePendingNotchSingle" type="button">保留为单点</button><button id="cancelPendingNotch" type="button">取消</button></div></div>` : ""}</div>`;
}

function recordNotchAlignmentPoint(entity) {
  if (!entity || state.manufacturingRound !== "notch") return;
  if (entity.entity_type !== "NOTCH_PAIR" && String(entity.layer) !== "4") {
    showToast("当前关系需要点击刀口标记");
    return;
  }
  const relationType = state.activeNotchRelationType || notchRelationOptions()[0]?.id;
  const option = notchRelationOptions().find((item) => item.id === relationType);
  if (!relationType || !option) return;
  const relations = [...notchAlignmentRelations()];
  const relationIndex = relations.findIndex((item) => item.relation_type === relationType);
  const relation = relationIndex >= 0 ? { ...relations[relationIndex], pairs: [...(relations[relationIndex].pairs || [])] } : {
    id: `${state.current.case_id}:alignment:${relationType}`,
    relation_type: relationType,
    display_name: option.label,
    side_a: option.side_a,
    side_b: option.side_b,
    pairs: [],
    review: "approved",
  };
  const used = new Set(relation.pairs.flatMap((pair) => [pair.notch_a_id, pair.notch_b_id]).filter(Boolean));
  if (used.has(entity.id)) { showToast("这个刀口已经用于当前关系"); return; }
  const pending = state.pendingNotchPair;
  if (!pending || pending.relation_type !== relationType) {
    const nextIndex = Math.max(0, ...relation.pairs.map((pair) => Number(pair.pair_index) || 0)) + 1;
    state.pendingNotchPair = {
      relation_type: relationType,
      pair_index: nextIndex,
      notch_a_id: entity.id,
      notch_a_source_entity_ids: entity.source_entity_ids || [],
      notch_a_geometry: entity.geometry || {},
    };
    updateUndoButton();
    showToast(`已标记 ${nextIndex}A，请点击另一块裁片上的 ${nextIndex}B`);
    renderNotchNumberOverlays();
    return;
  }
  if (pending.notch_a_id === entity.id) { showToast("请选择另一块裁片上的对应刀口"); return; }
  relation.pairs.push({
    pair_index: pending.pair_index,
    notch_a_id: pending.notch_a_id,
    notch_b_id: entity.id,
    notch_a_source_entity_ids: pending.notch_a_source_entity_ids || [],
    notch_b_source_entity_ids: entity.source_entity_ids || [],
    notch_a_geometry: pending.notch_a_geometry || {},
    notch_b_geometry: entity.geometry || {},
    relation_type: relationType,
    review: "approved",
  });
  if (relationIndex >= 0) relations[relationIndex] = relation; else relations.push(relation);
  setByPath(state.current.annotations, "manufacturing.notch_alignment_relations", relations);
  const labels = { ...getByPath(state.current.annotations, "manufacturing.entity_labels", {}) };
  [
    { id: pending.notch_a_id, geometry: pending.notch_a_geometry, sourceIds: pending.notch_a_source_entity_ids },
    { id: entity.id, geometry: entity.geometry, sourceIds: entity.source_entity_ids },
  ].forEach((item) => {
    labels[item.id] = { ...labels[item.id], dxf_entity_id: item.id, dxf_layer: "4", entity_type: "NOTCH_PAIR", geometry: item.geometry || {}, source_entity_ids: item.sourceIds || [], line_role: "notch", relation_type: relationType, review: "approved", source: "human_notch_alignment" };
  });
  setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  state.pendingNotchPair = null;
  scheduleSave();
  applyDxfAnnotationStyles();
  renderNotchNumberOverlays();
  showToast(`已完成第 ${pending.pair_index} 组对位：${option.label}`);
}

function savePendingNotchAsSingle() {
  const pending = state.pendingNotchPair;
  if (!pending || !state.current) return;
  const option = notchRelationOptions().find((item) => item.id === pending.relation_type);
  if (!option) return;
  const relations = [...notchAlignmentRelations()];
  const relationIndex = relations.findIndex((item) => item.relation_type === pending.relation_type);
  const relation = relationIndex >= 0 ? { ...relations[relationIndex], pairs: [...(relations[relationIndex].pairs || [])] } : {
    id: `${state.current.case_id}:alignment:${pending.relation_type}`,
    relation_type: pending.relation_type,
    display_name: option.label,
    side_a: option.side_a,
    side_b: option.side_b,
    pairs: [],
    review: "approved",
  };
  relation.pairs.push({
    pair_index: pending.pair_index,
    notch_a_id: pending.notch_a_id,
    notch_b_id: null,
    notch_a_source_entity_ids: pending.notch_a_source_entity_ids || [],
    notch_a_geometry: pending.notch_a_geometry || {},
    relation_type: pending.relation_type,
    cardinality: "single",
    review: "approved",
  });
  if (relationIndex >= 0) relations[relationIndex] = relation; else relations.push(relation);
  setByPath(state.current.annotations, "manufacturing.notch_alignment_relations", relations);
  const labels = { ...getByPath(state.current.annotations, "manufacturing.entity_labels", {}) };
  labels[pending.notch_a_id] = {
    ...labels[pending.notch_a_id],
    dxf_entity_id: pending.notch_a_id,
    dxf_layer: "4",
    entity_type: "NOTCH_PAIR",
    geometry: pending.notch_a_geometry || {},
    source_entity_ids: pending.notch_a_source_entity_ids || [],
    line_role: "notch",
    relation_type: pending.relation_type,
    review: "approved",
    source: "human_notch_alignment_single",
  };
  setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  state.pendingNotchPair = null;
  scheduleSave();
  applyDxfAnnotationStyles();
  renderNotchNumberOverlays();
  renderManufacturingDecision();
  showToast(`已保留第 ${pending.pair_index} 个单点：${option.label}`);
}

function removeNotchAlignmentPair(relationType, pairIndex) {
  const relations = notchAlignmentRelations().map((relation) => relation.relation_type === relationType
    ? { ...relation, pairs: (relation.pairs || []).filter((pair) => Number(pair.pair_index) !== Number(pairIndex)) }
    : relation);
  setByPath(state.current.annotations, "manufacturing.notch_alignment_relations", relations);
  state.pendingNotchPair = null;
  scheduleSave();
  renderNotchNumberOverlays();
  renderManufacturingDecision();
}

function pieceClassLabel(value) {
  for (const group of PIECE_TAXONOMY) for (const branch of group.branches) {
    const leaf = branch.leaves.find(([candidate]) => candidate === value);
    if (leaf) return leaf[1];
  }
  return value;
}

function pieceRoleForClass(value) {
  if (value.startsWith("neckline.")) return "collar";
  if (value.startsWith("cuff.")) return "cuff";
  if (value.startsWith("body.front.")) return "front_body";
  if (value.startsWith("body.back.")) return "back_body";
  if (value === "body.placket") return "placket";
  if (value.startsWith("sleeve.")) return "sleeve";
  return "unknown";
}

function semanticCounts(key) {
  const aggregate = state.current?.dxf?.semantic_counts?.[key];
  if (aggregate) return aggregate;
  const counts = {};
  (state.current?.dxf?.entities || []).forEach((entity) => {
    const value = entity.semantic?.[key];
    if (value && value !== "unknown") counts[value] = (counts[value] || 0) + 1;
  });
  return counts;
}

function applySelectedGeometryAnnotation() {
  if (!state.dxfSelectedEntities.length) {
    showToast("请先选择要标注的线条");
    return;
  }
  const labels = { ...getByPath(state.current.annotations, "manufacturing.entity_labels", {}) };
  const chainId = state.dxfDraft.edge_chain_id || (state.dxfSelectedEntities.length > 1 ? `chain_${Date.now().toString(36)}` : "");
  state.dxfSelectedEntities.forEach((entity, index) => {
    const previous = labels[entity.id] || {};
    labels[entity.id] = {
      ...previous,
      dxf_entity_id: entity.id,
      dxf_layer: entity.layer,
      dxf_handle: entity.handle || null,
      dxf_parent_handle: entity.parent_handle || null,
      entity_type: entity.entity_type,
      geometry: entity.geometry,
      source_entity_ids: entity.source_entity_ids || [],
      line_role: state.dxfDraft.line_role,
      edge_semantic: state.dxfDraft.edge_semantic,
      piece_role: state.dxfDraft.piece_role,
      seam_allowance_mm: state.dxfDraft.seam_allowance_mm === "" ? null : Number(state.dxfDraft.seam_allowance_mm),
      edge_chain_id: chainId || null,
      edge_chain_order: chainId ? index : null,
      piece_instance_id: state.dxfDraft.piece_instance_id || null,
      seam_pair_id: state.dxfDraft.seam_pair_id || null,
      paired_chain_id: state.dxfDraft.paired_chain_id || null,
      writeback_layer: WRITEBACK_LAYERS[state.dxfDraft.line_role] || "AI4M_ANNOTATION",
      review: "approved",
      source: "human_line_role",
    };
  });
  setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  refreshNotchAssignments();
  refreshSeamPairCandidates();
  scheduleSave();
  applyDxfAnnotationStyles();
  showToast(`已保存 ${state.dxfSelectedEntities.length} 条线 · ${lineRoleLabel(state.dxfDraft.line_role)}`);
  renderManufacturingDecision();
}

function bindManufacturingActions() {
  $("#savePendingNotchSingle")?.addEventListener("click", savePendingNotchAsSingle);
  $("#cancelPendingNotch")?.addEventListener("click", () => {
    state.pendingNotchPair = null;
    updateUndoButton();
    renderNotchNumberOverlays();
    renderManufacturingDecision();
  });
  $$('[data-notch-relation-type]').forEach((button) => button.addEventListener("click", () => {
    state.activeNotchRelationType = button.dataset.notchRelationType;
    state.pendingNotchPair = null;
    updateUndoButton();
    renderNotchNumberOverlays();
    renderManufacturingDecision();
  }));
  $$('[data-remove-notch-pair]').forEach((button) => button.addEventListener("click", () => removeNotchAlignmentPair(button.dataset.removeNotchPair, button.dataset.notchPairIndex)));
  $$('[data-go-writeback-round]').forEach((button) => button.addEventListener("click", () => {
    const round = MANUFACTURING_ROUNDS.find((item) => item.key === button.dataset.goWritebackRound);
    if (!round) return;
    setManufacturingRound(round.key);
  }));
  $$('[data-line-role]').forEach((button) => button.addEventListener("click", () => {
    state.dxfDraft.line_role = button.dataset.lineRole;
    state.dxfDraft.edge_semantic = button.dataset.edgeSemantic || button.dataset.lineRole;
    applySelectedGeometryAnnotation();
  }));
  $$('[data-edge-semantic]').forEach((button) => button.addEventListener("click", () => {
    state.dxfDraft.edge_semantic = button.dataset.edgeSemantic;
    renderManufacturingDecision();
  }));
  $$('[data-piece-role]').forEach((button) => button.addEventListener("click", () => {
    state.dxfDraft.piece_role = button.dataset.pieceRole;
    renderManufacturingDecision();
  }));
  $$('[data-assign-notch-chain]').forEach((button) => button.addEventListener("click", () => assignSelectedNotchesToChain(button.dataset.assignNotchChain)));
  $("#edgeChainId")?.addEventListener("input", (event) => { state.dxfDraft.edge_chain_id = event.target.value.trim(); });
  $("#seamAllowanceMm")?.addEventListener("input", (event) => { state.dxfDraft.seam_allowance_mm = event.target.value; });
  $("#pieceInstanceId")?.addEventListener("input", (event) => { state.dxfDraft.piece_instance_id = event.target.value.trim(); });
  $("#seamPairId")?.addEventListener("input", (event) => { state.dxfDraft.seam_pair_id = event.target.value.trim(); });
  $("#pairedChainId")?.addEventListener("input", (event) => { state.dxfDraft.paired_chain_id = event.target.value.trim(); });
  $("#applyGeometryAnnotation")?.addEventListener("click", applySelectedGeometryAnnotation);
  $("#runVlmLayerPreannotation")?.addEventListener("click", runVlmLayerPreannotation);
  $$('[data-piece-group]').forEach((button) => button.addEventListener("click", () => {
    state.pieceGroup = button.dataset.pieceGroup;
    renderManufacturingDecision();
  }));
  $$('[data-piece-branch]').forEach((button) => button.addEventListener("click", () => {
    state.pieceBranch[state.pieceGroup] = button.dataset.pieceBranch;
    renderManufacturingDecision();
  }));
  $$('[data-piece-value]').forEach((button) => button.addEventListener("click", () => {
    if (!state.dxfSelectedEntities.length) { showToast("请先点击或框选左侧 DXF 线条"); return; }
    const current = new Set(getByPath(state.current.annotations, "manufacturing.piece_classes", []));
    const labels = { ...getByPath(state.current.annotations, "manufacturing.entity_labels", {}) };
    const targetClass = button.dataset.pieceValue;
    const remove = state.dxfSelectedEntities.every((entity) => labels[entity.id]?.piece_class === targetClass);
    if (remove) {
      state.dxfSelectedEntities.forEach((entity) => delete labels[entity.id]);
    } else {
      state.dxfSelectedEntities.forEach((entity) => {
        labels[entity.id] = {
          dxf_entity_id: entity.id,
          dxf_layer: entity.layer,
          entity_type: entity.entity_type,
          geometry: entity.geometry,
          piece_class: targetClass,
          piece_role: pieceRoleForClass(targetClass),
          review: "approved",
        };
      });
    }
    current.clear();
    Object.values(labels).forEach((item) => item.piece_class && current.add(item.piece_class));
    setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
    setByPath(state.current.annotations, "manufacturing.piece_classes", [...current]);
    scheduleSave();
    renderManufacturingDecision();
  }));
  $("#exportPatternIr")?.addEventListener("click", () => downloadCaseArtifact("ir", "pattern-ir.json"));
  $("#writebackDxf")?.addEventListener("click", () => downloadCaseArtifact("annotated-dxf", "annotated.dxf"));
  $("#downloadProcessSheet")?.addEventListener("click", () => downloadCaseArtifact("process-sheet", "manufacturing-process-sheet.json"));
  $("#generateWritebackPreview")?.addEventListener("click", generateWritebackPreview);
  $$('[data-focus-seam]').forEach((button) => button.addEventListener("click", () => focusSeamCandidate(button.dataset.focusSeam)));
  $$('[data-accept-seam]').forEach((button) => button.addEventListener("click", () => applySeamCandidate(button.dataset.acceptSeam, "accepted")));
  $$('[data-reject-seam]').forEach((button) => button.addEventListener("click", () => applySeamCandidate(button.dataset.rejectSeam, "rejected")));
  $$('[data-clear-seam]').forEach((button) => button.addEventListener("click", () => clearAcceptedSeam(button.dataset.clearSeam)));
  $$('[data-writeback-feedback]').forEach((button) => button.addEventListener("click", () => setWritebackFeedback(button.dataset.writebackFeedback)));
  $$('[data-object-feedback-type]').forEach((button) => button.addEventListener("click", () => setObjectWritebackFeedback(button.dataset.objectFeedbackType, button.dataset.objectFeedbackId, button.dataset.objectFeedbackStatus)));
}

function setWritebackFeedback(status) {
  const labels = {
    opened_ok: "CAD 能打开，结构基本可读",
    geometry_wrong: "几何位置或线条回写有误",
    seam_wrong: "缝合关系回写有误",
    layer_wrong: "图层/线型分类回写有误",
  };
  const iterations = [...getByPath(state.current.annotations, "manufacturing.writeback_iterations", [])];
  if (!iterations.length) return;
  const index = iterations.length - 1;
  iterations[index] = {
    ...iterations[index],
    feedback: {
      status,
      label: labels[status] || status,
      updated_at: new Date().toISOString(),
      source: "human_cad_check",
    },
  };
  setByPath(state.current.annotations, "manufacturing.writeback_iterations", iterations);
  scheduleSave();
  renderManufacturingDecision();
  showToast(`已记录回写反馈：${labels[status] || status}`);
}

function setObjectWritebackFeedback(type, objectId, status) {
  const typeLabels = {
    edge_chain: "边链",
    seam_pair: "缝合候选",
    notch_assignment: "刀口吸附",
  };
  const statusLabels = { ok: "没问题", wrong: "有误" };
  const iterations = [...getByPath(state.current.annotations, "manufacturing.writeback_iterations", [])];
  if (!iterations.length) { showToast("请先生成一次回写 DXF，再记录对象反馈"); return; }
  const index = iterations.length - 1;
  const previous = iterations[index].object_feedback || [];
  const nextFeedback = {
    type,
    object_id: objectId,
    status,
    label: `${typeLabels[type] || type} ${statusLabels[status] || status}`,
    updated_at: new Date().toISOString(),
    source: "human_cad_object_check",
  };
  iterations[index] = {
    ...iterations[index],
    object_feedback: [...previous.filter((item) => !(item.type === type && item.object_id === objectId)), nextFeedback],
  };
  setByPath(state.current.annotations, "manufacturing.writeback_iterations", iterations);
  scheduleSave();
  renderManufacturingDecision();
  showToast(`已记录${typeLabels[type] || type}反馈：${statusLabels[status] || status}`);
}

function summarizeWritebackFeedback(iterations) {
  const feedbacks = (iterations || []).map((item) => item.feedback?.status).filter(Boolean);
  const objectFeedbacks = (iterations || []).flatMap((item) => item.object_feedback || []);
  const counts = feedbacks.reduce((acc, status) => {
    acc[status] = (acc[status] || 0) + 1;
    return acc;
  }, {});
  const objectCounts = objectFeedbacks.reduce((acc, item) => {
    const key = `${item.type}:${item.status}`;
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const total = feedbacks.length + objectFeedbacks.length;
  const recommendations = [];
  if (counts.geometry_wrong) recommendations.push("几何错：优先检查 SVG viewBox、DXF 坐标回写和 polyline 点序。");
  if (counts.seam_wrong) recommendations.push("缝合错：优先复核已接受 seam candidate，并调低长度相似但语义弱的自动配对。");
  if (counts.layer_wrong) recommendations.push("图层错：优先调整 VLM layer_role 提示词和图层继承规则。");
  if (objectCounts["edge_chain:wrong"]) recommendations.push(`边链错 ${objectCounts["edge_chain:wrong"]} 个：下一轮应优先改进净样线分段和上下左右边语义。`);
  if (objectCounts["notch_assignment:wrong"]) recommendations.push(`刀口吸附错 ${objectCounts["notch_assignment:wrong"]} 个：下一轮应缩小吸附容差，或要求人工覆盖后再生成缝合候选。`);
  if (objectCounts["seam_pair:wrong"]) recommendations.push(`缝合候选错 ${objectCounts["seam_pair:wrong"]} 个：下一轮应提高刀口匹配权重，降低单纯长度相似配对权重。`);
  if (counts.opened_ok && !recommendations.length) recommendations.push("回写稳定：可继续扩大自动标注覆盖率。");
  const dominant = Object.entries(counts).sort((a, b) => b[1] - a[1])[0]?.[0] || "";
  return {
    total,
    counts,
    object_counts: objectCounts,
    dominant,
    title: dominant === "opened_ok" ? "整体稳定" : dominant ? `${counts[dominant]} 次 ${({ geometry_wrong: "几何错", seam_wrong: "缝合错", layer_wrong: "图层错", opened_ok: "能打开" })[dominant] || dominant}` : objectFeedbacks.length ? "对象级反馈已记录" : "暂无反馈",
    severity: dominant && dominant !== "opened_ok" ? "warn" : "ok",
    recommendations,
  };
}

function automationTuning() {
  const summary = summarizeWritebackFeedback(getByPath(state.current?.annotations || {}, "manufacturing.writeback_iterations", []));
  const objectCounts = summary.object_counts || {};
  const notchWrong = objectCounts["notch_assignment:wrong"] || 0;
  const notchOk = objectCounts["notch_assignment:ok"] || 0;
  const seamWrong = objectCounts["seam_pair:wrong"] || 0;
  const seamOk = objectCounts["seam_pair:ok"] || 0;
  const edgeWrong = objectCounts["edge_chain:wrong"] || 0;
  const notchToleranceFactor = notchWrong >= 2 ? 0.55 : notchWrong ? 0.75 : notchOk >= 3 ? 1.1 : 1;
  const seamSimilarityThreshold = seamWrong >= 2 ? 0.68 : seamWrong ? 0.56 : 0.45;
  const lengthWeight = seamWrong ? 0.28 : 0.4;
  const notchWeight = seamWrong || notchOk ? 0.14 : 0.05;
  const mode = edgeWrong ? "先复核边链" : notchWrong ? "收紧刀口吸附" : seamWrong ? "收紧缝合候选" : summary.counts?.opened_ok || seamOk || notchOk ? "扩大自动化" : "默认";
  return {
    mode,
    notch_tolerance_factor: notchToleranceFactor,
    seam_similarity_threshold: seamSimilarityThreshold,
    seam_length_weight: lengthWeight,
    seam_notch_weight: notchWeight,
    edge_wrong_count: edgeWrong,
    notch_wrong_count: notchWrong,
    seam_wrong_count: seamWrong,
  };
}

function focusSeamCandidate(candidateId) {
  state.focusedSeamCandidateId = state.focusedSeamCandidateId === candidateId ? "" : candidateId;
  applyDxfAnnotationStyles();
  renderManufacturingDecision();
  showToast(state.focusedSeamCandidateId ? "已高亮候选缝合 A/B 边链" : "已取消缝合高亮");
}

function chainById(chainId) {
  return getByPath(state.current?.annotations || {}, "manufacturing.edge_chain_candidates", []).find((chain) => chain.id === chainId);
}

function assignSelectedNotchesToChain(chainId) {
  const chain = chainById(chainId);
  if (!chain) { showToast("没有找到目标边链"); return; }
  const labels = { ...getByPath(state.current.annotations, "manufacturing.entity_labels", {}) };
  const selectedNotches = state.dxfSelectedEntities.filter((entity) => labels[entity.id]?.line_role === "notch" || state.dxfDraft.line_role === "notch");
  if (!selectedNotches.length) { showToast("请先选择刀口线，再点目标边链"); return; }
  selectedNotches.forEach((entity) => {
    const previous = labels[entity.id] || {};
    labels[entity.id] = {
      ...previous,
      dxf_entity_id: entity.id,
      dxf_layer: entity.layer,
      dxf_handle: entity.handle || previous.dxf_handle || null,
      dxf_parent_handle: entity.parent_handle || previous.dxf_parent_handle || null,
      entity_type: entity.entity_type,
      geometry: entity.geometry,
      line_role: "notch",
      edge_semantic: previous.edge_semantic || "unknown",
      piece_role: previous.piece_role && previous.piece_role !== "unknown" ? previous.piece_role : (chain.piece_role || "unknown"),
      piece_instance_id: previous.piece_instance_id || chain.piece_instance_id || null,
      notch_edge_chain_id: chain.id,
      notch_relation: {
        type: "notch_on_edge_chain",
        edge_chain_id: chain.id,
        piece_instance_id: chain.piece_instance_id || previous.piece_instance_id || null,
        edge_semantic: chain.edge_semantic || "unknown",
        confidence: 1,
        source: "human_notch_edge_override",
      },
      writeback_layer: WRITEBACK_LAYERS.notch,
      review: "approved",
    };
  });
  setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  refreshNotchAssignments();
  refreshSeamPairCandidates();
  scheduleSave();
  applyDxfAnnotationStyles();
  renderManufacturingDecision();
  showToast(`已把 ${selectedNotches.length} 个刀口指定到 ${label(chain.edge_semantic || "unknown")}`);
}

function applySeamCandidate(candidateId, review) {
  const manufacturing = getByPath(state.current.annotations, "manufacturing", {});
  const candidates = [...(manufacturing.seam_pair_candidates || [])];
  const index = candidates.findIndex((item) => item.id === candidateId);
  if (index < 0) return;
  candidates[index] = {
    ...candidates[index],
    review,
    reviewed_at: new Date().toISOString(),
    reviewer: "human",
  };
  if (review === "accepted") {
    const labels = { ...(manufacturing.entity_labels || {}) };
    const [chainA, chainB] = candidates[index].chain_ids || [];
    Object.values(labels).forEach((label) => {
      if (label.edge_chain_id === chainA) {
        label.seam_pair_id = candidates[index].id;
        label.paired_chain_id = chainB;
        label.review = label.review === "vlm_suggested" ? "approved_with_seam_candidate" : label.review;
      }
      if (label.edge_chain_id === chainB) {
        label.seam_pair_id = candidates[index].id;
        label.paired_chain_id = chainA;
        label.review = label.review === "vlm_suggested" ? "approved_with_seam_candidate" : label.review;
      }
    });
    setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  }
  setByPath(state.current.annotations, "manufacturing.seam_pair_candidates", candidates);
  scheduleSave();
  renderManufacturingDecision();
  showToast(review === "accepted" ? "已接受缝合候选，并写入实体关系" : "已忽略该缝合候选");
}

function clearAcceptedSeam(candidateId) {
  const manufacturing = getByPath(state.current.annotations, "manufacturing", {});
  const candidates = [...(manufacturing.seam_pair_candidates || [])];
  const index = candidates.findIndex((item) => item.id === candidateId);
  if (index < 0) return;
  const labels = { ...(manufacturing.entity_labels || {}) };
  Object.values(labels).forEach((label) => {
    if (label.seam_pair_id !== candidateId) return;
    delete label.seam_pair_id;
    delete label.paired_chain_id;
    if (label.review === "approved_with_seam_candidate") label.review = "vlm_suggested";
  });
  candidates[index] = {
    ...candidates[index],
    review: "candidate",
    reviewed_at: new Date().toISOString(),
    reviewer: "human",
  };
  setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  setByPath(state.current.annotations, "manufacturing.seam_pair_candidates", candidates);
  if (state.focusedSeamCandidateId === candidateId) state.focusedSeamCandidateId = "";
  scheduleSave();
  applyDxfAnnotationStyles();
  renderManufacturingDecision();
  showToast("已撤销缝合关系，并清理实体回写字段");
}

function computeWritebackQa() {
  const manufacturing = getByPath(state.current?.annotations || {}, "manufacturing", {});
  const labels = manufacturing.entity_labels || {};
  const pieces = manufacturing.piece_candidates || [];
  const chains = manufacturing.edge_chain_candidates || [];
  const seamCandidates = manufacturing.seam_pair_candidates || [];
  const acceptedSeams = seamCandidates.filter((item) => item.review === "accepted");
  const keyChains = chains.filter((chain) => ["shoulder", "side_seam", "armhole", "sleeve_cap", "cuff_edge"].includes(chain.edge_semantic));
  const acceptedChainIds = new Set(acceptedSeams.flatMap((item) => item.chain_ids || []));
  const unpairedKeyChains = keyChains.filter((chain) => !acceptedChainIds.has(chain.id));
  const lineRoleCounts = Object.values(labels).reduce((counts, label) => {
    if (label.line_role) counts[label.line_role] = (counts[label.line_role] || 0) + 1;
    return counts;
  }, {});
  const issues = [];
  if (!Object.keys(labels).length) issues.push("还没有实体标注，无法生成有效回写。");
  if (!pieces.length) issues.push("还没有闭合裁片候选，建议先对净样线/裁剪线层运行 VLM。");
  if (!chains.length) issues.push("还没有候选边链，领口/袖窿/侧缝等关系难以回写。");
  if (keyChains.length && unpairedKeyChains.length) issues.push(`${unpairedKeyChains.length} 条关键边链尚未接受缝合关系。`);
  if (!lineRoleCounts.seam_allowance) issues.push("尚未发现缝份线；如果 DXF 有缝份层，建议单独运行 VLM。");
  const status = !Object.keys(labels).length || !pieces.length ? "bad" : issues.length ? "warn" : "ok";
  return {
    status,
    title: status === "ok" ? "可试回写" : status === "warn" ? "建议检查" : "信息不足",
    entity_count: Object.keys(labels).length,
    piece_count: pieces.length,
    edge_chain_count: chains.length,
    seam_candidate_count: seamCandidates.length,
    accepted_seam_count: acceptedSeams.length,
    unpaired_key_chain_count: unpairedKeyChains.length,
    line_role_counts: lineRoleCounts,
    issues,
  };
}

function computeWritebackLayerReadiness() {
  const manufacturing = getByPath(state.current?.annotations || {}, "manufacturing", {});
  const labels = manufacturing.entity_labels || {};
  const pieces = manufacturing.piece_candidates || [];
  const chains = manufacturing.edge_chain_candidates || [];
  const notches = manufacturing.notch_assignments || [];
  const seams = (manufacturing.seam_pair_candidates || []).filter((item) => item.review === "accepted");
  const roleCounts = Object.values(labels).reduce((counts, item) => {
    if (item.line_role) counts[item.line_role] = (counts[item.line_role] || 0) + 1;
    return counts;
  }, {});
  const atomReady = Object.keys(labels).length > 0;
  const hasEssentialRoles = Boolean(roleCounts.net_boundary || roleCounts.cut_line);
  return [
    {
      phase: "00_INDEX",
      layer: "AI4M_00_INDEX",
      title: "索引层",
      round: "foundation",
      status: atomReady ? "ok" : "bad",
      detail: atomReady ? "会写入所有 AI4M 回写层目录。" : "还没有任何实体标注。",
    },
    {
      phase: "01_ATOM",
      layer: "AI4M_01_ATOM_*",
      title: "原子线角色",
      round: "foundation",
      status: atomReady && hasEssentialRoles ? "ok" : atomReady ? "warn" : "bad",
      detail: `${Object.keys(labels).length} 条实体 · 净样/裁剪 ${roleCounts.net_boundary || 0}/${roleCounts.cut_line || 0} · 缝份 ${roleCounts.seam_allowance || 0} · 刀口 ${roleCounts.notch || 0}`,
    },
    {
      phase: "02_EDGE_CHAIN",
      layer: "AI4M_02_EDGE_CHAIN",
      title: "有序边链",
      round: "edge",
      status: chains.length ? "ok" : atomReady ? "warn" : "bad",
      detail: chains.length ? `${chains.length} 条边链会回写，含领口/袖窿/侧缝等。` : "还没有边链候选；请先跑净样线层 VLM 或框选线链。",
    },
    {
      phase: "03_PIECE",
      layer: "AI4M_03_PIECE",
      title: "裁片实例",
      round: "foundation",
      status: pieces.length ? "ok" : atomReady ? "warn" : "bad",
      detail: pieces.length ? `${pieces.length} 个裁片候选会回写。` : "还没有闭合裁片候选；优先检查净样线/裁剪线层。",
    },
    {
      phase: "04_RELATION",
      layer: "AI4M_04_RELATION",
      title: "刀口与缝合关系",
      round: notches.length ? "seam" : "notch",
      status: seams.length || notches.length ? seams.length ? "ok" : "warn" : "bad",
      detail: `${notches.length} 个刀口吸附 · ${seams.length} 条已接受缝合。`,
    },
    {
      phase: "05_QA",
      layer: "AI4M_05_QA",
      title: "质检摘要",
      round: "foundation",
      status: atomReady ? "ok" : "bad",
      detail: atomReady ? "会写入实体、边链、裁片、刀口和缝合数量。" : "等待基础标注后生成 QA 摘要。",
    },
  ];
}

async function currentDxfLayerPayload() {
  const svg = $("#dxfPreview svg");
  if (!svg || !state.dxfActiveLayer) return null;
  const targetLayer = state.dxfActiveLayer;
  const elements = [...svg.querySelectorAll(`[data-dxf-selectable="true"][data-dxf-layer="${CSS.escape(targetLayer)}"]`)];
  const entities = elements.map((element, index) => ({ ...dxfEntityFromElement(element), visual_index: index + 1 }));
  const clone = svg.cloneNode(true);
  clone.querySelectorAll(".dxf-hit-target, [data-dxf-hit-layer]").forEach((node) => node.remove());
  clone.querySelectorAll("[data-dxf-layer]").forEach((node) => {
    if (node.dataset.dxfLayer !== targetLayer) node.remove();
  });
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("width", "1200");
  clone.setAttribute("height", "900");
  const ns = "http://www.w3.org/2000/svg";
  const markerLayer = document.createElementNS(ns, "g");
  markerLayer.setAttribute("aria-label", "VLM 实体编号");
  const viewBox = svg.viewBox?.baseVal;
  const markerRadius = Math.max(Math.max(viewBox?.width || 100, viewBox?.height || 100) / 125, 3);
  elements.forEach((element, index) => {
    let box;
    try { box = element.getBBox(); } catch { return; }
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    const group = document.createElementNS(ns, "g");
    group.setAttribute("transform", `translate(${x} ${y})`);
    const circle = document.createElementNS(ns, "circle");
    circle.setAttribute("r", String(markerRadius));
    circle.setAttribute("fill", "#ffffff");
    circle.setAttribute("stroke", "#111827");
    circle.setAttribute("stroke-width", String(markerRadius * 0.16));
    const textNode = document.createElementNS(ns, "text");
    textNode.setAttribute("y", String(markerRadius * 0.36));
    textNode.setAttribute("fill", "#111827");
    textNode.setAttribute("font-size", String(markerRadius * 1.05));
    textNode.setAttribute("font-weight", "900");
    textNode.setAttribute("text-anchor", "middle");
    textNode.textContent = String(index + 1);
    group.append(circle, textNode);
    markerLayer.appendChild(group);
  });
  clone.appendChild(markerLayer);
  const svgText = new XMLSerializer().serializeToString(clone);
  const svgPngDataUrl = await svgTextToPngDataUrl(svgText);
  return {
    layer: targetLayer,
    task_mode: state.manufacturingRound === "seam" ? "line_semantics" : "piece_roles",
    entities,
    svg_text: svgText,
    svg_png_data_url: svgPngDataUrl,
    svg_data_url: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svgText)}`,
  };
}

function svgTextToPngDataUrl(svgText) {
  return new Promise((resolve) => {
    const image = new Image();
    const blob = new Blob([svgText], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    image.onload = () => {
      try {
        const canvas = document.createElement("canvas");
        canvas.width = 1200;
        canvas.height = 900;
        const context = canvas.getContext("2d");
        context.fillStyle = "#050807";
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/png"));
      } catch {
        resolve("");
      } finally {
        URL.revokeObjectURL(url);
      }
    };
    image.onerror = () => { URL.revokeObjectURL(url); resolve(""); };
    image.src = url;
  });
}

async function runVlmLayerPreannotation() {
  if (!state.current || !state.dxfActiveLayer) return;
  const completedLayer = state.dxfActiveLayer;
  const payload = await currentDxfLayerPayload();
  if (!payload?.entities.length) { showToast("当前图层没有可预标注线条"); return; }
  state.vlmRunning = true;
  renderManufacturingDecision();
  setSaveState("VLM 识别中…");
  try {
    const result = await api(caseApi(state.current.case_id, "vlm-preannotate"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const currentEntities = new Map(payload.entities.map((entity) => [entity.id, entity]));
    const labels = { ...getByPath(state.current.annotations, "manufacturing.entity_labels", {}) };
    const suggestions = Object.entries(result.entity_labels || {});
    suggestions.forEach(([id, suggestion]) => {
      const entity = currentEntities.get(suggestion.dxf_entity_id || id);
      if (!entity) return;
      const lineRole = suggestion.line_role || suggestion.line_type || "unknown";
      labels[entity.id] = {
        ...labels[entity.id],
        ...suggestion,
        dxf_entity_id: entity.id,
        dxf_layer: entity.layer,
        dxf_handle: entity.handle || null,
        dxf_parent_handle: entity.parent_handle || null,
        entity_type: entity.entity_type,
        geometry: entity.geometry,
        line_role: lineRole,
        edge_semantic: suggestion.edge_semantic || suggestion.edge || labels[entity.id]?.edge_semantic || "unknown",
        piece_role: suggestion.piece_role || labels[entity.id]?.piece_role || "unknown",
        writeback_layer: WRITEBACK_LAYERS[lineRole] || "AI4M_ANNOTATION",
        review: "vlm_suggested",
        source: "autodl_vlm",
      };
    });
    setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
    if (result.layer_annotation) {
      const layerAnnotations = { ...getByPath(state.current.annotations, "manufacturing.layer_annotations", {}) };
      layerAnnotations[result.layer_annotation.layer || completedLayer] = result.layer_annotation;
      setByPath(state.current.annotations, "manufacturing.layer_annotations", layerAnnotations);
    }
    if (Array.isArray(result.piece_candidates)) {
      const existing = getByPath(state.current.annotations, "manufacturing.piece_candidates", [])
        .filter((piece) => piece.source_layer !== completedLayer);
      const nextPieces = result.piece_candidates.map((piece) => ({ ...piece, source_layer: completedLayer }));
      setByPath(state.current.annotations, "manufacturing.piece_candidates", [...existing, ...nextPieces]);
    }
    if (Array.isArray(result.edge_chain_candidates)) {
      const existing = getByPath(state.current.annotations, "manufacturing.edge_chain_candidates", [])
        .filter((chain) => chain.source_layer !== completedLayer);
      const nextChains = result.edge_chain_candidates.map((chain) => ({ ...chain, source_layer: completedLayer }));
      setByPath(state.current.annotations, "manufacturing.edge_chain_candidates", [...existing, ...nextChains]);
    }
    if (Array.isArray(result.containment_assignments)) {
      const existing = getByPath(state.current.annotations, "manufacturing.containment_assignments", [])
        .filter((item) => item.source_layer !== completedLayer);
      const nextAssignments = result.containment_assignments.map((item) => ({ ...item, source_layer: completedLayer }));
      setByPath(state.current.annotations, "manufacturing.containment_assignments", [...existing, ...nextAssignments]);
    }
    if (Array.isArray(result.notch_assignments)) {
      const existing = getByPath(state.current.annotations, "manufacturing.notch_assignments", [])
        .filter((item) => item.source_layer !== completedLayer);
      const nextAssignments = result.notch_assignments.map((item) => ({ ...item, source_layer: completedLayer }));
      setByPath(state.current.annotations, "manufacturing.notch_assignments", [...existing, ...nextAssignments]);
    }
    refreshNotchAssignments();
    refreshSeamPairCandidates();
    scheduleSave();
    applyDxfAnnotationStyles();
    const seamCount = getByPath(state.current.annotations, "manufacturing.seam_pair_candidates", []).length;
    showToast(`VLM 已完成图层 ${completedLayer}：${suggestions.length} 条建议 · 裁片 ${result.piece_candidates?.length || 0} · 边链 ${result.edge_chain_candidates?.length || 0} · 缝合候选 ${seamCount}`);
  } catch (error) {
    showToast(`VLM 预标注失败：${error.message}`);
  } finally {
    state.vlmRunning = false;
    setSaveState("已自动保存", "ok");
    renderManufacturingDecision();
  }
}

function chainLength(chain, labels) {
  return (chain.source_entity_ids || []).reduce((total, id) => {
    const points = labels[id]?.geometry?.points || [];
    if (points.length < 2) return total;
    let sum = 0;
    for (let index = 1; index < points.length; index += 1) {
      const a = points[index - 1];
      const b = points[index];
      sum += Math.hypot(Number(a[0]) - Number(b[0]), Number(a[1]) - Number(b[1]));
    }
    return total + sum;
  }, 0);
}

function seamCompatibility(a, b) {
  if (!a || !b || a.id === b.id || a.piece_instance_id === b.piece_instance_id) return null;
  const pairKey = [a.edge_semantic, b.edge_semantic].sort().join("+");
  if (a.edge_semantic === "side_seam" && b.edge_semantic === "side_seam") return "side_seam";
  if (a.edge_semantic === "shoulder" && b.edge_semantic === "shoulder") return "shoulder";
  if (pairKey === "armhole+sleeve_cap") return "armhole_sleeve_cap";
  if (a.edge_semantic === "cuff_edge" && b.edge_semantic === "cuff_edge") return "cuff_edge";
  return null;
}

function geometryBounds(points = []) {
  const valid = points.filter((point) => Number.isFinite(Number(point?.[0])) && Number.isFinite(Number(point?.[1])));
  if (!valid.length) return null;
  const xs = valid.map((point) => Number(point[0]));
  const ys = valid.map((point) => Number(point[1]));
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) };
}

function normalizeBounds(bounds) {
  if (!bounds) return null;
  const minX = Number(bounds.minX ?? bounds.min_x);
  const maxX = Number(bounds.maxX ?? bounds.max_x);
  const minY = Number(bounds.minY ?? bounds.min_y);
  const maxY = Number(bounds.maxY ?? bounds.max_y);
  if (![minX, maxX, minY, maxY].every(Number.isFinite)) return null;
  return { minX, maxX, minY, maxY };
}

function mergeBounds(bounds) {
  const valid = bounds.map(normalizeBounds).filter(Boolean);
  if (!valid.length) return null;
  return {
    minX: Math.min(...valid.map((item) => item.minX)),
    maxX: Math.max(...valid.map((item) => item.maxX)),
    minY: Math.min(...valid.map((item) => item.minY)),
    maxY: Math.max(...valid.map((item) => item.maxY)),
  };
}

function boundsCenter(bounds) {
  return bounds ? [(bounds.minX + bounds.maxX) / 2, (bounds.minY + bounds.maxY) / 2] : null;
}

function pointNearBounds(point, bounds, tolerance) {
  bounds = normalizeBounds(bounds);
  if (!point || !bounds) return false;
  return point[0] >= bounds.minX - tolerance && point[0] <= bounds.maxX + tolerance
    && point[1] >= bounds.minY - tolerance && point[1] <= bounds.maxY + tolerance;
}

function pointDistanceToBounds(point, bounds) {
  bounds = normalizeBounds(bounds);
  if (!point || !bounds) return Infinity;
  const dx = point[0] < bounds.minX ? bounds.minX - point[0] : point[0] > bounds.maxX ? point[0] - bounds.maxX : 0;
  const dy = point[1] < bounds.minY ? bounds.minY - point[1] : point[1] > bounds.maxY ? point[1] - bounds.maxY : 0;
  return Math.hypot(dx, dy);
}

function chainBounds(chain, labels) {
  return normalizeBounds(chain.bbox) || mergeBounds((chain.source_entity_ids || []).map((id) => geometryBounds(labels[id]?.geometry?.points || [])));
}

function chainNotchCount(chain, labels, tuning = automationTuning()) {
  const bounds = chainBounds(chain, labels);
  if (!bounds) return 0;
  const span = Math.max(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY, 1);
  const tolerance = Math.max(span * 0.06 * tuning.notch_tolerance_factor, 4);
  return Object.values(labels).filter((item) => {
    if (item.line_role !== "notch") return false;
    if ((item.edge_chain_id && item.edge_chain_id === chain.id) || item.notch_edge_chain_id === chain.id) return true;
    if (item.piece_instance_id && chain.piece_instance_id && item.piece_instance_id !== chain.piece_instance_id) return false;
    return pointNearBounds(boundsCenter(geometryBounds(item.geometry?.points || [])), bounds, tolerance);
  }).length;
}

function refreshNotchAssignments() {
  const manufacturing = getByPath(state.current.annotations, "manufacturing", {});
  const labels = { ...(manufacturing.entity_labels || {}) };
  const chains = (manufacturing.edge_chain_candidates || []).filter((chain) => chain?.id);
  const tuning = automationTuning();
  const assignments = [];
  Object.values(labels).forEach((item) => {
    if (item.line_role !== "notch") return;
    const manualChain = item.notch_relation?.source === "human_notch_edge_override" ? chains.find((chain) => chain.id === item.notch_relation.edge_chain_id) : null;
    if (manualChain) {
      item.notch_edge_chain_id = manualChain.id;
      item.piece_instance_id ||= manualChain.piece_instance_id || null;
      item.piece_role = item.piece_role === "unknown" ? (manualChain.piece_role || "unknown") : item.piece_role;
      assignments.push({
        id: `${item.dxf_entity_id}_on_${manualChain.id}`,
        dxf_entity_id: item.dxf_entity_id,
        edge_chain_id: manualChain.id,
        piece_instance_id: manualChain.piece_instance_id || item.piece_instance_id || null,
        edge_semantic: manualChain.edge_semantic || "unknown",
        confidence: 1,
        relation: "notch_on_edge_chain",
        source: "human_notch_edge_override",
      });
      return;
    }
    const point = boundsCenter(geometryBounds(item.geometry?.points || []));
    if (!point) return;
    const match = chains.map((chain) => {
      const bounds = chainBounds(chain, labels);
      if (!bounds) return null;
      const span = Math.max(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY, 1);
      return { chain, bounds, distance: pointDistanceToBounds(point, bounds), tolerance: Math.max(span * 0.08 * tuning.notch_tolerance_factor, 4) };
    }).filter(Boolean)
      .filter((candidate) => !item.piece_instance_id || !candidate.chain.piece_instance_id || item.piece_instance_id === candidate.chain.piece_instance_id)
      .sort((a, b) => a.distance - b.distance)[0];
    if (!match || match.distance > match.tolerance) return;
    const confidence = Math.max(0.45, Math.round((1 - match.distance / match.tolerance) * 100) / 100);
    item.notch_edge_chain_id = match.chain.id;
    item.notch_relation = {
      type: "notch_on_edge_chain",
      edge_chain_id: match.chain.id,
      piece_instance_id: match.chain.piece_instance_id || item.piece_instance_id || null,
      edge_semantic: match.chain.edge_semantic || "unknown",
      distance: Math.round(match.distance * 1000) / 1000,
      confidence,
      source: "browser_geometry_nearest_edge_chain",
      tuning_mode: tuning.mode,
    };
    item.piece_instance_id ||= match.chain.piece_instance_id || null;
    item.piece_role = item.piece_role === "unknown" ? (match.chain.piece_role || "unknown") : item.piece_role;
    assignments.push({
      id: `${item.dxf_entity_id}_on_${match.chain.id}`,
      dxf_entity_id: item.dxf_entity_id,
      edge_chain_id: match.chain.id,
      piece_instance_id: match.chain.piece_instance_id || item.piece_instance_id || null,
      edge_semantic: match.chain.edge_semantic || "unknown",
      distance: item.notch_relation.distance,
      confidence,
      relation: "notch_on_edge_chain",
      source: "browser_geometry_nearest_edge_chain",
      tuning_mode: tuning.mode,
    });
  });
  setByPath(state.current.annotations, "manufacturing.entity_labels", labels);
  setByPath(state.current.annotations, "manufacturing.notch_assignments", assignments);
  return assignments;
}

function refreshSeamPairCandidates() {
  const manufacturing = getByPath(state.current.annotations, "manufacturing", {});
  const labels = manufacturing.entity_labels || {};
  const chains = (manufacturing.edge_chain_candidates || []).filter((chain) => chain.edge_semantic && chain.edge_semantic !== "unknown");
  const tuning = automationTuning();
  const candidates = [];
  for (let i = 0; i < chains.length; i += 1) {
    for (let j = i + 1; j < chains.length; j += 1) {
      const a = chains[i];
      const b = chains[j];
      const relation = seamCompatibility(a, b);
      if (!relation) continue;
      const lenA = chainLength(a, labels);
      const lenB = chainLength(b, labels);
      const notchCount = chainNotchCount(a, labels, tuning) + chainNotchCount(b, labels, tuning);
      const maxLen = Math.max(lenA, lenB, 1);
      const lengthSimilarity = 1 - Math.min(Math.abs(lenA - lenB) / maxLen, 1);
      if (lengthSimilarity < tuning.seam_similarity_threshold) continue;
      candidates.push({
        id: `seam_${relation}_${candidates.length + 1}`,
        relation,
        edge_semantic: relation,
        chain_ids: [a.id, b.id],
        edge_a: { chain_id: a.id, piece_instance_id: a.piece_instance_id, piece_role: a.piece_role, length: lenA },
        edge_b: { chain_id: b.id, piece_instance_id: b.piece_instance_id, piece_role: b.piece_role, length: lenB },
        confidence: Math.min(0.98, Math.round((0.45 + lengthSimilarity * tuning.seam_length_weight + Math.min(notchCount, 2) * tuning.seam_notch_weight) * 100) / 100),
        notch_count: notchCount,
        notch_priority: notchCount > 0,
        tuning_mode: tuning.mode,
        tuning: {
          seam_similarity_threshold: tuning.seam_similarity_threshold,
          seam_length_weight: tuning.seam_length_weight,
          seam_notch_weight: tuning.seam_notch_weight,
        },
        source: "geometry_edge_chain_pair_candidate",
        review: "candidate",
      });
    }
  }
  setByPath(state.current.annotations, "manufacturing.seam_pair_candidates", candidates.sort((a, b) => Number(b.notch_priority) - Number(a.notch_priority) || b.confidence - a.confidence).slice(0, 24));
}

async function generateWritebackPreview({ activateCompare = true, throwOnError = false } = {}) {
  if (!state.current) return;
  try {
    recordWritebackIteration();
    await saveCurrent(state.current.status, true);
    setSaveState("正在生成 IR…");
    const button = $("#generateWritebackPreview");
    if (button) { button.disabled = true; button.textContent = "正在生成 IR…"; }
    setSaveState("正在回写 DXF…");
    if (button) button.textContent = "正在回写 DXF…";
    const result = await api(caseApi(state.current.case_id, "writeback-preview"));
    setSaveState("正在重新解析…");
    if (button) button.textContent = "正在重新解析…";
    state.writebackPreview = result;
    setSaveState("预览可用", "ok");
    showToast("IR、回写 DXF 与重解析预览已生成");
    if (activateCompare) await setDxfCompareMode("writeback");
    return result;
  } catch (error) {
    setSaveState("生成失败", "bad");
    showToast(`生成失败：${error.message}`);
    if (throwOnError) throw error;
    return null;
  }
}

async function downloadCaseArtifact(action, suffix) {
  if (!state.current) return;
  try {
    if (action === "annotated-dxf") recordWritebackIteration();
    await saveCurrent(state.current.status, true);
    const progressText = { ir: "正在生成 IR…", "annotated-dxf": "正在回写 DXF…", "process-sheet": "正在生成制造工艺单…" };
    setSaveState(progressText[action] || "正在生成文件…");
    const response = await fetch(caseApi(state.current.case_id, action));
    if (!response.ok) throw new Error((await response.text()) || response.statusText);
    const blob = await response.blob();
    const href = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = href;
    link.download = `${state.current.case_id}.${suffix}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(href);
    setSaveState("已自动保存", "ok");
    const doneText = { ir: "Pattern IR 已导出", "annotated-dxf": "已导出由 IR 生成的回写 DXF，原文件未覆盖", "process-sheet": "制造工艺单已导出" };
    showToast(doneText[action] || "文件已导出");
  } catch (error) {
    setSaveState("导出失败", "bad");
    showToast(`导出失败：${error.message}`);
  }
}

function recordWritebackIteration() {
  const manufacturing = getByPath(state.current.annotations, "manufacturing", {});
  const qa = computeWritebackQa();
  const labels = manufacturing.entity_labels || {};
  const iterations = Array.isArray(manufacturing.writeback_iterations) ? manufacturing.writeback_iterations : [];
  const item = {
    id: `writeback_${Date.now().toString(36)}`,
    created_at: new Date().toISOString(),
    case_id: state.current.case_id,
    entity_count: Object.keys(labels).length,
    layer_annotation_count: Object.keys(manufacturing.layer_annotations || {}).length,
    piece_candidate_count: (manufacturing.piece_candidates || []).length,
    edge_chain_candidate_count: (manufacturing.edge_chain_candidates || []).length,
    notch_assignment_count: (manufacturing.notch_assignments || []).length,
    seam_pair_candidate_count: (manufacturing.seam_pair_candidates || []).length,
    accepted_seam_pair_count: (manufacturing.seam_pair_candidates || []).filter((item) => item.review === "accepted").length,
    qa_status: qa.status,
    qa_issues: qa.issues,
    qa_snapshot: qa,
    writeback_layer_readiness: computeWritebackLayerReadiness(),
    selected_layer: state.dxfActiveLayer,
    note: "前端触发 annotated DXF 生成；请用 CAD 查看回写图层和 XDATA 后继续修正。",
  };
  setByPath(state.current.annotations, "manufacturing.writeback_iterations", [...iterations.slice(-9), item]);
}

async function loadDxfReport() {
  const shouldRenderManufacturingPanel = () => state.stage === "manufacturing" && state.manufacturingRound !== "foundation";
  if (!state.current || !hasDxfFile(state.current)) {
    state.dxfReport = null;
    if (shouldRenderManufacturingPanel()) renderManufacturingDecision();
    return;
  }
  try {
    const result = await api(caseApi(state.current.case_id, "dxf-report"));
    state.dxfReport = result.report;
  } catch (error) { showToast(`DXF 检查失败：${error.message}`); }
  // DXF 报告可能晚于样衣图返回，不能覆盖第 1 轮的可交互语义表单。
  if (shouldRenderManufacturingPanel()) renderManufacturingDecision();
}

async function runCadPreannotation() {
  const button = $("#runCadPreannotation");
  if (button) { button.disabled = true; button.textContent = "AI 正在识别…"; }
  try {
    const result = await api(caseApi(state.current.case_id, "cad-preannotate"), { method: "POST" });
    state.current = result.case;
    await loadDxfReport();
    renderManufacturing();
    showToast("裁片和关键边预标注已更新");
  } catch (error) { showToast(`预标注失败：${error.message}`); }
}

async function generateSeams() {
  const button = $("#generateSeams");
  if (button) { button.disabled = true; button.textContent = "正在生成候选…"; }
  try {
    const result = await api(caseApi(state.current.case_id, "cad-seam-candidates"), { method: "POST" });
    state.current = result.case;
    renderManufacturingDecision();
    showToast("缝合候选已刷新");
  } catch (error) { showToast(`生成失败：${error.message}`); }
}

function renderMicroSteps(steps, activeIndex, onSelect) {
  $("#microSteps").innerHTML = steps.map((step, index) => `<button class="micro-step ${index === activeIndex ? "active" : ""}" type="button" data-step="${index}">${step.short}</button>`).join("");
  $$("#microSteps [data-step]").forEach((button) => button.addEventListener("click", () => onSelect(Number(button.dataset.step))));
}

function setDecisionHeader(eyebrow, title, help, index, total) {
  $("#microStepLabel").textContent = eyebrow;
  $("#decisionTitle").textContent = title;
  $("#decisionHelp").textContent = help;
  $("#stepCounter").textContent = `${index} / ${total}`;
}

function updateFooter(index, total) {
  $("#previousStep").disabled = index === 0;
  $("#previousStep").textContent = state.stage === "semantic" ? "上一步" : "上一轮";
  $("#nextStep").innerHTML = state.stage === "semantic" ? "确认并下一项 <span>Enter</span>" : "完成本轮，进入下一轮 <span>Enter</span>";
  $("#nextStep").classList.toggle("hidden", index === total - 1);
  $("#finishStage").classList.toggle("hidden", index !== total - 1);
  $("#finishStage").textContent = state.stage === "semantic" ? "完成语义标注" : "完成制造文件标注";
}

function previousStep() {
  if (!state.current) return;
  if (isCompletionPoolView()) return;
  const semanticRound = state.stage === "semantic" || (state.stage === "manufacturing" && state.manufacturingRound === "foundation");
  if (semanticRound) state.semanticStep = Math.max(0, state.semanticStep - 1);
  else {
    const index = Math.max(0, MANUFACTURING_ROUNDS.findIndex((round) => round.key === state.manufacturingRound));
    setManufacturingRound(MANUFACTURING_ROUNDS[Math.max(0, index - 1)].key, false);
  }
  renderCurrent();
}

function nextStep() {
  if (!state.current) return;
  if (isCompletionPoolView()) return;
  const semanticRound = state.stage === "semantic" || (state.stage === "manufacturing" && state.manufacturingRound === "foundation");
  if (semanticRound) {
    if (state.semanticStep < SEMANTIC_STEPS.length - 1) state.semanticStep += 1;
    else if (state.stage === "manufacturing") setManufacturingRound("edge", false);
    else return finishStage();
  } else {
    const index = Math.max(0, MANUFACTURING_ROUNDS.findIndex((round) => round.key === state.manufacturingRound));
    if (index < MANUFACTURING_ROUNDS.length - 1) setManufacturingRound(MANUFACTURING_ROUNDS[index + 1].key, false);
    else return finishStage();
  }
  renderCurrent();
}

async function finishStage() {
  if (!state.current) return;
  if (state.stage === "manufacturing") {
    const qa = computeWritebackQa();
    if (qa.status === "bad") {
      showToast(`制造结构还不能回写：${qa.issues[0] || "请先完成图层与裁片"}`);
      return;
    }
    setSaveState("正在测试 IR 与 DXF 回写…");
    let preview;
    try {
      preview = await generateWritebackPreview({ activateCompare: false, throwOnError: true });
    } catch {
      showToast("回写测试失败，任务仍保留在待处理池");
      return;
    }
    const previewPassed = Boolean(
      preview?.ok
      && preview?.ir?.case_id === state.current.case_id
      && preview?.qa?.geometry?.source_geometry_preserved
      && preview?.qa?.labels?.failed_count === 0
      && preview?.qa?.pieces?.complete
    );
    setByPath(state.current.annotations, "manufacturing.completion_writeback_test", {
      tested_at: new Date().toISOString(),
      passed: previewPassed,
      stages: preview?.stages || [],
      ir_case_id: preview?.ir?.case_id || null,
      source_geometry_preserved: Boolean(preview?.qa?.geometry?.source_geometry_preserved),
      failed_label_count: preview?.qa?.labels?.failed_count ?? null,
      reparsed_entity_count: preview?.reparsed?.entity_count || 0,
      reparsed_ai4m_entity_count: preview?.reparsed?.ai4m_entity_count || 0,
      qa: preview?.qa || {},
    });
    if (!previewPassed) {
      await saveCurrent(state.current.status, true);
      showToast("回写测试未通过：请检查裁片边界或源 DXF 几何，再重新完成");
      return;
    }
  }
  const status = state.stage === "semantic" ? "semantic_reviewed" : "ir_generated";
  await saveCurrent(status, true);
  updateCaseSummary(status);
  showToast(state.stage === "semantic" ? "语义标注已完成" : "IR 与 DXF 回写测试通过，数据已进入完成池");
  renderQueue();
}

async function flagIssue() {
  if (!state.current) return;
  await saveCurrent("needs_fix", true);
  updateCaseSummary("needs_fix");
  showToast("已标记为需要处理，数据不会丢失");
  renderQueue();
}

function markCurrentUnknown() {
  if (!state.current) return;
  if (state.stage === "manufacturing") {
    const round = MANUFACTURING_ROUNDS.find((item) => item.key === state.manufacturingRound);
    showToast(`${round?.title || "本轮"}已跳过，现有标注不会被删除`);
    nextStep();
    return;
  }
  const step = SEMANTIC_STEPS[state.semanticStep];
  step.fields.forEach((path) => setByPath(state.current.annotations, path, MULTI_VALUE_KEYS.has(path.split(".").at(-1)) ? [] : "unknown"));
  scheduleSave();
  renderSemanticDecision();
  showToast("本步骤已标记为看不出来");
}

function scheduleSave() {
  rememberAnnotationChange();
  clearTimeout(state.saveTimer);
  setSaveState("等待自动保存…");
  state.saveTimer = window.setTimeout(() => saveCurrent(state.current.status), 450);
}

function rememberAnnotationChange() {
  if (!state.current || state.historyApplying) return;
  const snapshot = JSON.stringify(state.current.annotations || {});
  if (!state.annotationSnapshot) {
    state.annotationSnapshot = snapshot;
    updateUndoButton();
    return;
  }
  if (snapshot === state.annotationSnapshot) return;
  state.annotationHistory.push(state.annotationSnapshot);
  if (state.annotationHistory.length > 50) state.annotationHistory.shift();
  state.annotationSnapshot = snapshot;
  updateUndoButton();
}

function updateUndoButton() {
  const button = $("#dxfUndo");
  if (button) button.disabled = !state.pendingNotchPair && !state.annotationHistory.length;
}

async function undoLastAnnotationChange() {
  if (!state.current) return;
  if (state.pendingNotchPair) {
    state.pendingNotchPair = null;
    clearDxfSelection(false);
    renderNotchNumberOverlays();
    renderManufacturingDecision();
    updateUndoButton();
    showToast("已撤销未完成的刀口点");
    return;
  }
  const previous = state.annotationHistory.pop();
  if (!previous) {
    showToast("没有可撤销的标注");
    updateUndoButton();
    return;
  }
  clearTimeout(state.saveTimer);
  state.historyApplying = true;
  try {
    state.current.annotations = JSON.parse(previous);
    state.annotationSnapshot = previous;
    state.pendingNotchPair = null;
    clearDxfSelection(false);
    renderCurrent();
    updateUndoButton();
    showToast("已撤销上一步标注");
    await saveCurrent(state.current.status, true);
  } finally {
    state.historyApplying = false;
  }
}

async function saveCurrent(status, immediate = false) {
  if (!state.current || state.saving) return;
  clearTimeout(state.saveTimer);
  state.saving = true;
  setSaveState("正在保存…");
  try {
    const result = await api(caseApi(state.current.case_id, "annotations"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        annotations: state.current.annotations,
        status: status || state.current.status,
        compact: true,
      }),
    });
    if (result.case) state.current = result.case;
    else {
      state.current.status = result.status || status || state.current.status;
      state.current.updated_at = result.updated_at || state.current.updated_at;
      if (result.quality) state.current.quality = result.quality;
    }
    state.annotationSnapshot = JSON.stringify(state.current.annotations || {});
    setSaveState("已自动保存", "ok");
    if (!immediate) updateCaseSummary(state.current.status);
  } catch (error) {
    setSaveState("保存失败", "bad");
    showToast(`保存失败：${error.message}`);
  } finally { state.saving = false; }
}

function updateCaseSummary(status) {
  const item = state.cases.find((candidate) => candidate.case_id === state.current.case_id);
  if (item) item.status = status;
  state.current.status = status;
}

function setSaveState(text, mode = "") {
  $("#saveState").textContent = text;
  $("#saveState").style.color = mode === "bad" ? "#fca5a5" : mode === "ok" ? "#86efac" : "#cbd5e1";
}

function setZoom(value) {
  state.zoom = Math.max(.5, Math.min(2.5, value));
  $("#garmentImage").style.transform = `scale(${state.zoom})`;
}

function categoryConflict() {
  const style = `${state.current.title || ""} ${state.current.collection_fields?.style_name || ""}`;
  const category = state.current.annotations?.sample?.category;
  if (/(棒球服|夹克|外套)/.test(style) && category === "tshirt") return `款式名称包含“${style.match(/棒球服|夹克|外套/)?.[0]}”，但当前品类是“T恤”，请重点核对。`;
  return "";
}

function firstPreviewImage(caseData) {
  for (const files of Object.values(caseData.files || {})) for (const rel of files) if (/\.(jpg|jpeg|png|webp)$/i.test(rel)) return rel;
  for (const files of Object.values(caseData.files || {})) for (const rel of files) if (/\/(file|image|clipboard)/i.test(rel)) return rel;
  return null;
}

function hasDxfFile(caseData) {
  if (!caseData) return false;
  if (caseData.has_dxf === true || Number(caseData.dxf?.entity_count || caseData.dxf?.stats?.entity_count) > 0) return true;
  return Object.values(caseData.files || {}).flat().some((rel) => String(rel).toLowerCase().endsWith(".dxf"));
}
function fileUrl(caseId, rel) { return `/files/${encodeURIComponent(caseId)}/${rel.split("/").map(encodeURIComponent).join("/")}`; }
function isFilled(value) { return Array.isArray(value) ? value.length > 0 : ![undefined, null, "", "unknown", "other"].includes(value); }
function escapeHtml(value) { return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;"); }

let toastTimer;
function showToast(message) {
  clearTimeout(toastTimer);
  $("#toast").textContent = message;
  $("#toast").classList.remove("hidden");
  toastTimer = window.setTimeout(() => $("#toast").classList.add("hidden"), 2600);
}

init();
