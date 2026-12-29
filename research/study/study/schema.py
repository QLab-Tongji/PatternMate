SCALE_7 = [(str(i), str(i)) for i in range(1, 8)]
SCALE_5 = [(str(i), str(i)) for i in range(1, 6)]
SCALE_FIT = [(str(i), str(i)) for i in range(-3, 4)]
SCALE_10 = [(str(i), str(i)) for i in range(0, 11)]
UNFIT_PARTS = [
    ("neck", "领口"),
    ("shoulder", "肩部"),
    ("chest", "胸部"),
    ("waist", "腰部"),
    ("hem", "下摆"),
    ("arm", "上臂"),
    ("sleeve", "袖长"),
    ("cuff", "袖口"),
    ("none", "没有明显不合适的位置"),
]
PROBLEM_LEVEL = [("none", "没有"), ("minor", "有，但不影响穿着"), ("affects", "有，并影响部分活动"), ("cannot", "无法正常穿着")]
DURATION = [("under15", "少于15分钟"), ("15-60", "15–60分钟"), ("1-3h", "1–3小时"), ("halfday", "半天"), ("fullday", "一整天或更长")]
FIT_PARTS = [("neck", "领口宽松程度"), ("shoulder", "肩部宽松程度"), ("chest", "胸部宽松程度"), ("waist", "腰部宽松程度"), ("hem", "下摆宽松程度"), ("arm", "上臂宽松程度"), ("cuff", "袖口宽松程度")]
LENGTH_PARTS = [("body", "整体衣长"), ("sleeve", "袖长")]


def field(name, label, kind="text", required=False, options=None, help_text=""):
    return {
        "name": name,
        "label": label,
        "kind": kind,
        "required": required,
        "options": options or [],
        "help": help_text,
    }


def heading(name, label, help_text=""):
    return field(name, label, "heading", help_text=help_text)


def round_block(prefix, title, blurb):
    return [
        heading(f"{prefix}_heading", title, blurb),
        field(f"{prefix}_overall_score", "综合考虑合身、舒适、活动性和外观，请给这件衣服打分", "scale", True, SCALE_10, "0 非常差；10 非常好"),
        *[
            field(f"{prefix}_outcome_{index}", label, "scale", True, SCALE_7, "1 非常不同意；7 非常同意")
            for index, label in enumerate(
                [
                    "这件衣服整体上适合我的身体。",
                    "这件衣服穿着舒适。",
                    "真实服装的外观符合系统中的设计方案。",
                    "我愿意在日常生活中穿这件衣服。",
                ],
                1,
            )
        ],
        field(f"{prefix}_unfit_parts", "请标出这件衣服不合适的位置（可多选）", "checkboxes", True, UNFIT_PARTS),
        *[field(f"{prefix}_fit_{part}", label, "scale", False, SCALE_FIT, "-3 非常紧；0 刚好；+3 非常松") for part, label in FIT_PARTS],
        *[field(f"{prefix}_length_{part}", label, "scale", False, SCALE_FIT, "-3 明显过短；0 刚好；+3 明显过长") for part, label in LENGTH_PARTS],
        field(f"{prefix}_wear_duration", "这件衣服实际穿着多久？", "radio", True, DURATION),
        field(f"{prefix}_problem_level", "穿着这件衣服时是否出现明显问题？", "radio", True, PROBLEM_LEVEL),
        field(f"{prefix}_problem_text", "请具体说明哪里不合适、为什么不合适", "textarea"),
        field(f"{prefix}_one_change", "如果可以改一次，最想改这件衣服的哪里？", "textarea"),
    ]


STAGES = {
    "consent": {
        "title": "知情同意",
        "intro": "请分别确认研究参与、可选的影像授权，以及人像的学术使用（Academic Use）。你可以随时退出研究。",
        "fields": [
            field("participate", "我已阅读研究说明，并自愿参加本研究。", "checkbox", True),
            field("audio", "我同意研究人员录制访谈音频。", "checkbox"),
            field("photo", "我同意研究人员拍摄服装试穿照片。", "checkbox"),
            field("video", "我同意研究人员拍摄服装试穿视频。", "checkbox"),
            field("anonymous_publication", "我同意在无法识别身份的情况下用于论文或展示。", "checkbox"),
            field("identifiable_publication", "我同意在论文或展示中使用可辨认本人身份的影像。", "checkbox"),
            field("portrait_academic_use", "我同意将包含本人可辨认人像的试穿照片或视频用于学术用途（Academic Use），包括论文发表、学术会议、答辩和教学展示。", "checkbox", help_text="此授权仅限非商业的学术使用；不同意不影响继续参加研究。"),
            field("portrait_academic_use_name", "如同意上述人像学术使用，请在此签署姓名"),
        ],
    },
    "pre": {
        "title": "设计前问卷",
        "intro": "请告诉我们你的背景和本次设计目标。身体尺寸将在设计系统中单独录入。",
        "fields": [
            field("age_group", "年龄段", "radio", True, [("18-24", "18–24岁"), ("25-34", "25–34岁"), ("35-44", "35–44岁"), ("45-54", "45–54岁"), ("55+", "55岁及以上"), ("prefer_not", "不愿透露")]),
            field("gender", "性别", "radio", False, [("woman", "女性"), ("man", "男性"), ("nonbinary", "非二元性别/其他"), ("prefer_not", "不愿透露")]),
            field("occupation", "目前的职业或专业领域（可选）"),
            field("garment_experience", "服装设计、制版或缝纫经验", "radio", False, [("none", "从未接触"), ("little", "有少量兴趣或体验"), ("study", "有一定学习经历"), ("professional", "有相关工作经验")]),
            field("digital_familiarity", "使用数字设计工具的熟悉程度", "scale", False, SCALE_7, "1 完全不熟悉；7 非常熟悉"),
            field("custom_clothing", "此前是否接触过定制服装", "radio", False, [("never", "从未"), ("size", "购买过尺寸定制服装"), ("style", "购买过款式定制服装"), ("made", "自己设计或制作过服装")]),
            field("use_scenarios", "希望这件衣服用于哪些场景？", "checkboxes", False, [("daily", "日常休闲"), ("work", "工作或学习"), ("social", "社交活动"), ("formal", "正式场合"), ("outdoor", "运动或户外"), ("expression", "表达个人风格")]),
            field("fit_preference", "偏好的服装松量", "radio", False, [("fitted", "修身"), ("close", "合体"), ("regular", "常规"), ("relaxed", "宽松"), ("oversized", "非常宽松"), ("unsure", "不确定")]),
            field("fit_issues", "购买成衣时容易出现不合身的位置", "checkboxes", False, [("shoulder", "肩部"), ("chest", "胸部"), ("waist", "腰部"), ("length", "衣长"), ("sleeve", "袖长"), ("neck", "领口"), ("cuff", "袖口"), ("none", "很少遇到")]),
            field("design_intent", "请描述你希望设计的衣服", "textarea", True, help_text="可以描述版型、颜色、面料、图案、穿着场景和希望表达的感觉。"),
            field("priorities", "这件衣服对你最重要的方面（最多三项）", "checkboxes", False, [("fit", "合身"), ("comfort", "舒适"), ("mobility", "活动方便"), ("appearance", "外观"), ("expression", "个性表达"), ("fabric", "面料"), ("pattern", "图案"), ("versatility", "易于搭配"), ("unique", "独特性")]),
        ],
    },
    "post_system": {
        "title": "系统使用体验问卷",
        "intro": "请根据刚才的实际使用体验回答。SUS部分使用1–5分，其余体验题使用1–7分。",
        "fields": [
            field("task_completion", "是否完成了自己想要的设计？", "radio", True, [("yes", "是"), ("partial", "部分完成"), ("no", "没有完成")]),
            field("help_needed", "在多大程度上需要研究人员帮助？", "scale", True, SCALE_7, "1 完全不需要；7 非常需要"),
            field("digital_satisfaction", "对最终数字设计方案的整体满意度", "scale", True, SCALE_7, "1 非常不满意；7 非常满意"),
            *[
                field(f"sus_{i}", label, "scale", True, SCALE_5, "1 非常不同意；5 非常同意")
                for i, label in enumerate([
                    "我愿意经常使用这个系统。", "我觉得这个系统过于复杂。", "我觉得这个系统容易使用。", "我认为自己需要技术人员的帮助才能使用这个系统。", "我觉得系统中的各项功能整合得很好。", "我觉得系统中存在太多不一致的地方。", "我认为大多数人能够很快学会使用这个系统。", "我觉得这个系统使用起来很繁琐。", "使用这个系统时，我感到很有信心。", "我需要学习很多东西以后才能开始使用这个系统。"
                ], 1)
            ],
            *[
                field(f"experience_{i}", label, "scale", True, SCALE_7, "1 非常不同意；7 非常同意")
                for i, label in enumerate([
                    "系统帮助我表达了原本难以描述的服装需求。", "最终方案体现了我最初的设计想法。", "我能够控制设计过程中的重要决定。", "系统为我提供了足够的设计自由度。", "我能够理解自己的修改会如何影响最终设计。", "当结果不符合预期时，我能够方便地调整。", "我觉得最终方案是属于我的设计。", "我相信这个方案有可能被制作成真实服装。", "我愿意未来再次使用类似系统。", "我愿意推荐其他人使用类似系统。"
                ], 1)
            ],
            field("most_helpful", "系统中最有帮助的功能是什么？为什么？", "textarea"),
            field("confusing", "哪个环节最让你困惑或不满意？", "textarea"),
            field("missing_features", "希望增加哪些选择或修改功能？", "textarea"),
            field("unexpressed", "还有哪些想法没有被最终方案表达出来？", "textarea"),
            field("system_suggestion", "对系统还有什么建议？", "textarea"),
        ],
    },
    "wear": {
        "title": "成衣穿着后问卷",
        "intro": "我们制作了两轮成衣。请分别给第一轮（上一件）和第二轮打分，并标出不合适的位置。局部合身题中 0 表示刚好。拍摄人像前请确认学术使用授权。",
        "fields": [
            heading("portrait_consent_heading", "人像学术使用同意（Academic Use）", "如知情同意阶段尚未签署，请在此补签。不同意不影响继续填写穿着问卷。"),
            field("portrait_academic_use", "我同意将包含本人可辨认人像的试穿照片或视频用于学术用途（Academic Use），包括论文发表、学术会议、答辩和教学展示。", "checkbox", help_text="此授权仅限非商业的学术使用。"),
            field("portrait_academic_use_name", "如同意上述人像学术使用，请在此签署姓名"),
            *round_block("r1", "第一轮成衣（上一件）", "请根据实际穿着第一轮成衣的感受填写。"),
            *round_block("r2", "第二轮成衣", "请根据实际穿着第二轮成衣的感受填写。"),
            heading("compare_heading", "两轮比较", "请在分别评价两件衣服之后，再回答下面几题。"),
            field("preferred_round", "两轮相比，你更愿意日常穿着哪一件？", "radio", True, [("r1", "第一轮（上一件）"), ("r2", "第二轮"), ("same", "差不多 / 说不清")]),
            field("preferred_why", "为什么？两轮差在哪里？", "textarea"),
            field("style_expression", "哪一件更体现你的个人风格？为什么？", "textarea"),
            field("different_from_rtw", "与购买普通成衣相比有什么不同？", "textarea"),
            field("reuse_system", "我愿意再次使用类似系统。", "scale", True, SCALE_7, "1 非常不同意；7 非常同意"),
            field("recommend_system", "我愿意向其他人推荐这种设计方式。", "scale", True, SCALE_7, "1 非常不同意；7 非常同意"),
        ],
    },
}

STAGE_ORDER = [
    "consent",
    "pre",
    "post_system",
    "experience_interview",
    "contact",
    "wear",
    "wear_interview",
]


def get_stage_schema(stage):
    return STAGES.get(stage)


def validate_answers(stage, answers):
    schema = get_stage_schema(stage)
    if not schema:
        return {"stage": "未知问卷阶段"}
    errors = {}
    for item in schema["fields"]:
        if item["kind"] == "heading":
            continue
        value = answers.get(item["name"])
        if item["required"] and (value is None or value is False or value == "" or value == []):
            errors[item["name"]] = "此题为必填项"
    priorities = answers.get("priorities", [])
    if isinstance(priorities, list) and len(priorities) > 3:
        errors["priorities"] = "最多选择三项"
    return errors
