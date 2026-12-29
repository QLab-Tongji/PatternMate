/* Bilingual runtime i18n toggle (EN default / 中文) for PatternMate GMIR Annotator.
 * Translates visible DOM text & UI attributes without mutating values sent to server.py.
 */
(function () {
  const STORAGE_KEY = 'gmir_annotator_lang';
  const DICT = {
    // Page & topbar
    '五层 GMIR 标注平台 · PatternMate': 'Five-Stage GMIR Annotator · PatternMate',
    'GMIR 五层标注流程': 'Five-stage GMIR annotation workflow',
    '四轮制造标注 · AI4Manufacturing': 'Four-Round GMIR Annotation · PatternMate',
    '制造标注四轮流程': 'Four-round GMIR annotation workflow',
    '设计语义': 'Design Semantics',
    '品类、风格、场景、廓形': 'Category, style, scenario, silhouette',
    '部件语义': 'Component Semantics',
    '领型、袖型、袖口等模块': 'Collar, sleeve, cuff modules',
    '裁片角色': 'Pattern Roles',
    '前片、后片、袖片等': 'Front, back, sleeve pieces',
    '按品类确认前片、后片、袖片等': 'Confirm front, back, sleeve pieces',
    '线条角色': 'Line Roles',
    '肩线、袖窿、侧缝、下摆等': 'Shoulder, armhole, side seam, hem',
    '边界、领口、袖窿、肩线、缝份等': 'Boundary, neckline, armhole, seam',
    '刀口配对': 'Notch Matching',
    '对位点吸附与边链核对': 'Alignment snap & seam check',
    '缝合刀口关系': 'Assembly Notches',
    '刀口标记吸附、边链配对与核对': 'Notch snapping, seam pairing & check',
    '上传 DXF': 'Upload DXF',
    '上传记录': 'Uploads',
    '已连接': 'Connected',
    '当前显示全部批次；输入关键词可跨状态搜索': 'Showing all batches; enter keywords to search across statuses',
    '当前显示All批次；输入关键词可跨状态Search': 'Showing all batches; enter keywords to search across statuses',
    '没有符合条件的任务': 'No matching tasks found',
    '未选择款号': 'No case selected',
    '正在连接…': 'Connecting…',
    '快捷键': 'Shortcuts',

    // Queue & filters
    '搜索': 'Search',
    '搜索 C 开头款号、名称或客户': 'Search case ID (C...), name, or client',
    '清除搜索': 'Clear search',
    '输入款号、名称或客户即可搜索全部任务': 'Enter case ID, name, or client to search all tasks',
    '全部任务': 'All Tasks',
    '标注任务批次': 'Annotation task batch',
    '全部': 'All',
    '任务 A': 'Batch A',
    '任务 B': 'Batch B',
    '任务筛选': 'Task filter',
    '待处理': 'To Do',
    '只看异常': 'Issues Only',
    '完成池': 'Completed',

    // Canvas & DXF toolbar
    '从左侧选择一个任务': 'Select a task from the left panel',
    '系统会自动显示下一步需要确认的内容。': 'The system will automatically show the next item to confirm.',
    '缩小': 'Zoom out',
    '适应': 'Fit',
    '放大': 'Zoom in',
    '当前样衣': 'Current garment sample',
    '该样本没有样衣图': 'No garment photo for this case',
    '已选择': 'Selected',
    '单层视图': 'Single Layer',
    '整体视图': 'All Layers',
    'DXF 对照模式': 'DXF compare mode',
    '原始': 'Original',
    '标注': 'Annotated',
    '回写': 'Writeback',
    'DXF 展示方式': 'DXF display mode',
    'DXF 标注图层': 'DXF annotation layers',
    '框选': 'Box Select',
    '清空': 'Clear',
    '撤销': 'Undo',
    '撤销上一步（Ctrl/Cmd+Z）': 'Undo last action (Ctrl/Cmd+Z)',
    '缩小 DXF': 'Zoom out DXF',
    '放大 DXF': 'Zoom in DXF',
    '可标注 DXF 纸样': 'Annotatable DXF pattern',
    '点击线条选择 DXF 实体': 'Click lines to select DXF entities',
    '该样本没有 DXF 文件': 'No DXF file for this case',

    // Decision panel & footer
    '等待任务': 'Waiting',
    '选择左侧任务': 'Select a Task',
    '只需处理系统提示的下一项。': 'Follow the next prompted check.',
    '当前阶段步骤': 'Stage steps',
    '尚未选择案例': 'No case selected yet',
    '上一步': 'Previous',
    '看不出来': 'Uncertain',
    '标记问题': 'Flag Issue',
    '确认并下一项': 'Confirm & Next',
    '完成本阶段': 'Finish Stage',

    // Dialogs & status messages
    '关闭': 'Close',
    '确认并进入下一项': 'Confirm and move to next item',
    '上一步 / 下一步': 'Previous / Next step',
    '标记当前样本有问题': 'Flag current case as having an issue',
    'DXF 服务器上传记录': 'DXF Upload Log',
    '正在读取…': 'Loading…',
    '文件保存在 AutoDL 服务器案例目录，不存入 Vercel。': 'Files are stored in the server case directory.',
    '已自动保存': 'Auto-saved',
    '正在生成 IR…': 'Generating IR…',
    '正在回写 DXF…': 'Writing back DXF…',
    '正在重新解析…': 'Re-parsing…',
    '暂不指定': 'Unspecified',
    '待确认': 'Pending',
    '客户未填': 'Not provided',
    '没问题': 'OK',
    '有误': 'Incorrect',
    '能打开': 'Opens OK',
    '缝合错': 'Seam Error',
    '图层错': 'Layer Error',

    // Stepper & semantic labels
    '品类与穿着对象': 'Category & Target Wearer',
    '品类': 'Category',
    '场景': 'Scenario',
    '使用场景': 'Use Scenario',
    '风格': 'Style',
    '视觉风格': 'Visual Style',
    '身体个性化': 'Body Personalization',
    '身体个性': 'Body Fit & Comfort',
    '体型及廓形': 'Body Type & Silhouette',
    '体型廓形': 'Body & Silhouette',
    '时尚': 'Fashion',
    '上半身': 'Upper Body',
    '腰部': 'Waist',
    '胸部': 'Chest',
    '可保留单点': 'Single-point allowed',
    '先核对品类和穿着对象；后续裁片与线条标签会按这里的品类自动切换。': 'Confirm garment category and target wearer first; piece and line labels update automatically.',
    '选择这件服装适合的使用场景，可多选。': 'Select suitable use scenarios (multi-select).',
    '按主要视觉维度选择风格，可多选。': 'Select visual style tags (multi-select).',
    '确认覆盖度、合体度、活动度、视觉中心和面料舒适度。': 'Confirm coverage, fit, mobility, focal point, and fabric comfort.',
    '分别确认体型表达与服装整体廓形。': 'Confirm body expression and overall garment silhouette.',
    '先确认品类、风格、使用场景、廓形和穿着对象；VLM 预填后人工只改明显错误。': 'Confirm category, style, scenario, silhouette, and target wearer; adjust only clear VLM pre-fill errors.',
    '按品类标注前片、后片、袖片、领条、门襟、帽片等裁片实例。': 'Label pattern-piece instances (front, back, sleeve, collar, placket, etc.) by category.',
    '只核对成对刀口标记和对位关系，把刀口挂到正确边链，再确认缝合配对。': 'Check paired notches and alignment, attach each notch to its edge chain, and verify seam pairings.',

    // Garment categories, pieces & line roles (GMIR core taxonomy)
    'T恤': 'T-Shirt',
    '衬衫': 'Shirt',
    '前片': 'Front Piece',
    '后片': 'Back Piece',
    '袖片': 'Sleeve Piece',
    '袖子': 'Sleeve',
    '衣身': 'Bodice',
    '领口': 'Neckline',
    '前领口': 'Front Neckline',
    '后领口': 'Back Neckline',
    '领座': 'Collar Stand',
    '领面': 'Collar',
    '领片': 'Collar Piece',
    '衬衫领': 'Shirt Collar',
    '立领': 'Mandarin Collar',
    '圆领': 'Crew Neck',
    'T恤领': 'Tee Neckline',
    '尖领': 'Point Collar',
    '蝴蝶结系带领': 'Bow-Tie Collar',
    'V领': 'V-Neck',
    'POLO领': 'Polo Collar',
    '方领': 'Square Neck',
    '门襟': 'Placket',
    '袖口': 'Cuff',
    '袖克夫': 'Shirt Cuff',
    '袖口罗纹': 'Cuff Rib',
    '双层翻折袖口': 'French Cuff',
    '单折袖口': 'Single-Fold Cuff',
    '罗纹收口': 'Rib Cuff',
    '合体袖': 'Fitted Sleeve',
    '袖叉': 'Sleeve Placket',
    '袖山': 'Sleeve Cap',
    '袖窿': 'Armhole',
    '前袖窿': 'Front Armhole',
    '后袖窿': 'Back Armhole',
    '袖窿缝': 'Armhole Seam',
    '袖底缝': 'Underarm Seam',
    '肩缝': 'Shoulder Seam',
    '侧缝': 'Side Seam',
    '下摆': 'Hem',
    '下摆罗纹': 'Hem Rib',
    '缝份线': 'Seam Allowance Line',
    '纵向结构线': 'Vertical Structural Line',
    '横向结构线': 'Horizontal Structural Line',
    '裁片边界': 'Piece Boundary',
    '口袋': 'Pocket',
    '袋布': 'Pocket Bag',
    '口袋定位线': 'Pocket Placement Line',
    '刀口标记': 'Notch Mark',
  };

  // Pre-sort longest keys first so substring replacement never breaks longer phrases
  const KEYS = Object.keys(DICT).sort((a, b) => b.length - a.length);
  const origText = new WeakMap();
  const origAttrs = new WeakMap();
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  const CJK_RE = /[\u4e00-\u9fff]/;

  let currentLang = localStorage.getItem(STORAGE_KEY) || 'en';
  let applying = false;

  function translateString(str) {
    const trimmed = str.trim();
    if (!trimmed || !CJK_RE.test(trimmed)) return str;
    if (Object.prototype.hasOwnProperty.call(DICT, trimmed)) {
      return str.replace(trimmed, DICT[trimmed]);
    }
    let out = str;
    for (const k of KEYS) {
      if (out.includes(k)) out = out.split(k).join(DICT[k]);
    }
    return out;
  }

  function processTextNode(node) {
    if (!node || !node.nodeValue) return;
    const parent = node.parentElement;
    if (!parent || parent.tagName === 'SCRIPT' || parent.tagName === 'STYLE' || parent.dataset?.i18nIgnore !== undefined) return;
    if (!origText.has(node)) {
      if (!CJK_RE.test(node.nodeValue)) return;
      origText.set(node, node.nodeValue);
    }
    const base = origText.get(node);
    const next = currentLang === 'en' ? translateString(base) : base;
    if (node.nodeValue !== next) node.nodeValue = next;
  }

  function processElementAttrs(el) {
    if (!el || el.nodeType !== 1 || el.dataset?.i18nIgnore !== undefined) return;
    for (const attr of ATTRS) {
      if (!el.hasAttribute(attr)) continue;
      let map = origAttrs.get(el);
      if (!map) { map = {}; origAttrs.set(el, map); }
      const val = el.getAttribute(attr);
      if (!(attr in map)) {
        if (!CJK_RE.test(val || '')) continue;
        map[attr] = val;
      }
      const next = currentLang === 'en' ? translateString(map[attr]) : map[attr];
      if (val !== next) el.setAttribute(attr, next);
    }
  }

  function applyTree(root) {
    if (!root) return;
    applying = true;
    try {
      document.documentElement.lang = currentLang === 'en' ? 'en' : 'zh-CN';
      if (typeof document.title === 'string') {
        if (!origText.has(document)) origText.set(document, document.title);
        document.title = currentLang === 'en' ? translateString(origText.get(document)) : origText.get(document);
      }
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
      let node;
      while ((node = walker.nextNode())) {
        if (node.nodeType === 3) processTextNode(node);
        else if (node.nodeType === 1) processElementAttrs(node);
      }
      document.querySelectorAll('[data-lang-btn]').forEach((btn) => {
        btn.classList.toggle('active', btn.getAttribute('data-lang-btn') === currentLang);
        btn.setAttribute('aria-pressed', btn.getAttribute('data-lang-btn') === currentLang ? 'true' : 'false');
      });
    } finally {
      applying = false;
    }
  }

  function setLang(lang) {
    currentLang = lang === 'zh' ? 'zh' : 'en';
    localStorage.setItem(STORAGE_KEY, currentLang);
    applyTree(document.body);
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-lang-btn]').forEach((btn) => {
      btn.addEventListener('click', () => setLang(btn.getAttribute('data-lang-btn')));
    });
    applyTree(document.body);

    const observer = new MutationObserver((mutations) => {
      if (applying || currentLang !== 'en') return;
      applying = true;
      try {
        for (const m of mutations) {
          if (m.type === 'characterData') {
            processTextNode(m.target);
          } else if (m.type === 'attributes') {
            processElementAttrs(m.target);
          } else if (m.addedNodes?.length) {
            for (const n of m.addedNodes) {
              if (n.nodeType === 3) processTextNode(n);
              else if (n.nodeType === 1) {
                processElementAttrs(n);
                const w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
                let c;
                while ((c = w.nextNode())) {
                  if (c.nodeType === 3) processTextNode(c);
                  else if (c.nodeType === 1) processElementAttrs(c);
                }
              }
            }
          }
        }
      } finally {
        applying = false;
      }
    });
    observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  });

  window.GMIR_I18N = { setLang, getLang: () => currentLang };
})();
