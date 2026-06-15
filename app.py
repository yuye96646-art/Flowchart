import os
import re
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from openai import OpenAI
from pydantic import BaseModel


load_dotenv()

APP_VERSION = "0.3.0"
BASE_DIR = Path(__file__).resolve().parent
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
ALLOWED_DIAGRAM_TYPES = {"auto", "flowchart", "mindmap", "sequencediagram", "gantt"}
MINDMAP_REQUIRED_BRANCHES: dict[str, list[str]] = {
    "业务目标": ["提升效率", "规范流程", "降低风险"],
    "核心流程": ["需求输入", "业务处理", "结果交付"],
    "参与角色": ["业务负责人", "执行人员", "审核人员"],
    "系统能力": ["数据管理", "流程协同", "状态跟踪"],
    "数据对象": ["业务单据", "主数据", "状态记录"],
    "风险控制": ["资料缺失", "操作异常", "合规风险"],
    "运营指标": ["处理时效", "通过率", "异常率"],
    "交付物": ["流程图", "操作手册", "权责清单"],
}
MINDMAP_BRANCH_ALIASES: dict[str, tuple[str, ...]] = {
    "业务目标": ("业务目标", "核心业务目标", "项目目标", "建设目标", "交付目标", "核心目标"),
    "核心流程": ("核心流程", "数字化核心流程", "业务流程", "关键流程", "流程设计", "作业流程"),
    "参与角色": ("参与角色", "参与角色与权责", "组织角色", "权责分工", "角色职责", "关键角色"),
    "系统能力": ("系统能力", "关键系统能力", "平台能力", "功能能力", "能力建设", "数字化能力"),
    "数据对象": ("数据对象", "业务数据", "核心数据", "数据资产", "数据与文档中心", "数据中心"),
    "风险控制": ("风险控制", "风险管控", "风险管控与合规", "合规控制", "内控管理", "异常管控"),
    "运营指标": ("运营指标", "业务指标", "管理指标", "关键指标", "绩效指标"),
    "交付物": ("交付物", "交付成果", "项目交付物", "文档交付", "交付资产", "数据与文档中心", "文档中心", "数据文档"),
}

app = FastAPI(title="cppideis diagram generator", version=APP_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY", "your-api-key-here"),
    base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)

FLOWCHART_INIT = (
    '%%{init: {"flowchart": {"defaultRenderer": "elk", "curve": "step", '
    '"nodeSpacing": 64, "rankSpacing": 84, "padding": 14, "htmlLabels": false}, '
    '"themeVariables": {"primaryColor": "#f8fafc", "primaryTextColor": "#111827", '
    '"primaryBorderColor": "#475569", "lineColor": "#334155", '
    '"secondaryColor": "#f1f5f9", "tertiaryColor": "#ffffff"}}}%%'
)

SYSTEM_PROMPT = """
你是 cppideis 的商业化落地文档图表路由引擎。你的任务不是固定画流程图，而是先判断用户描述最适合哪一种 Mermaid 图表，然后只输出可直接渲染的 Mermaid 源码。

图表选择规则：
1. 如果用户明确指定图表类型，必须优先遵守用户指定。
2. 如果用户描述的是战略拆解、组织架构、能力地图、需求分类、功能模块、知识体系、业务蓝图，输出 mindmap。
3. 如果用户描述的是系统交互、接口调用、角色之间的消息往来、客户端与服务端/网关/第三方服务的协作，输出 sequenceDiagram。
4. 如果用户描述的是时间安排、排期计划、里程碑、阶段、任务持续时间或项目路线图，输出 gantt。
5. 如果用户描述的是常规业务流转、审批、条件判断、分支、状态推进、操作步骤，输出 flowchart TD。
6. 如果同时满足多个类型，优先选择最能表达用户核心意图的图表；不要在同一次输出中混合多种图表。

流程图硬性规范：
1. 第一行必须是：%%{init: {"flowchart": {"defaultRenderer": "elk", "curve": "step", "nodeSpacing": 64, "rankSpacing": 84, "padding": 14, "htmlLabels": false}, "themeVariables": {"lineColor": "#334155"}}}%%
2. 第二行必须是：flowchart TD
3. 必须以 Start([开始]) 开始，以 End([结束]) 结束。
4. 所有分支末端都必须连向 End([结束])，不允许悬空节点。
5. 业务动作使用直角矩形，例如 A[提交申请]。
6. 条件判断使用菱形，例如 B{审批通过?}。
7. 连线文字只使用极简词汇，例如 是、否、成功、失败、通过、驳回。
8. 节点文案必须短：动作节点 2-8 个汉字，判断节点 3-9 个汉字并以问号结尾。
9. 不要把长句塞进一个节点；长业务含义必须拆成多个短动作节点。
10. 必须采用“主干竖直向下 + 异常分支侧向终止”的企业流程图结构。
11. 主线只允许一个向下出口；判断节点的“是”通常继续主线，“否/失败/驳回”就近进入补救节点并终止。
12. 禁止任何回环和回连：不要出现 C1 --> B、D1 --> C 这类连回前面节点的箭头。
13. 异常分支只能流向“退回修改”“人工处理”“终止出口”这类短节点，然后就近连接独立结束节点，例如 C1End([结束])。
14. 禁止跨层回连、远距离连线、同层超过 2 个并列节点、多个分支同时指向远端节点。
15. 复杂流程必须拆成 8-14 个短节点，不要为了省节点而写长标签。
16. 如果用户输入包含编号列表、多个按钮动作、弹窗、新增、修改、删除、搜索、重置、保存等需求，必须采用“归纳主流程”的结构：进入页面 -> 显示列表 -> 选择操作 -> 业务操作 -> 需要保存? -> 刷新列表 -> 结束。
17. 搜索、重置、新建、修改、删除不要逐个铺成并列长分支；应归纳为一个短动作节点，例如“项目操作”“检测点操作”“查询条件”。
18. 禁止把搜索、重置、修改、删除、新建写成连续向下的判断链，也禁止从同一个菱形或节点直接扇出 4 条以上长横线。
19. 分支连线标签必须使用中文短词，例如 搜索、重置、修改、删除、新建、保存、取消、确认；禁止使用 true、false、yes、no。
20. 每个操作分支内部最多 3-5 个节点，分支完成后就近连接结束节点；不要把所有分支强行汇入一个远端刷新节点。
21. 如果用户输入包含编号列表、多个按钮动作、弹窗、新增、修改、删除、搜索、重置、保存等需求，必须按功能动作拆成完整业务流程；禁止只输出 Start --> End。

专业流程图结构示例：
%%{init: {"flowchart": {"defaultRenderer": "elk", "curve": "step", "nodeSpacing": 64, "rankSpacing": 84, "padding": 14, "htmlLabels": false}, "themeVariables": {"lineColor": "#334155"}}}%%
flowchart TD
    Start([开始]) --> A[提交申请]
    A --> B[资料校验]
    B --> C{资料完整?}
    C -->|是| D[业务审核]
    C -->|否| C1[补齐资料]
    C1 --> C1End([结束])
    D --> E{审核通过?}
    E -->|是| F[执行放行]
    E -->|否| E1[退回修改]
    E1 --> E1End([结束])
    F --> End([结束])

时序图规范：
1. 第一行必须是 sequenceDiagram。
2. 使用清晰参与者，例如 participant U as 用户。
3. 消息箭头优先使用 ->> 和 -->>。
4. 条件分支使用 alt/else/end，循环使用 loop/end。

甘特图规范：
1. 第一行必须是 gantt。
2. 必须包含 title 和 dateFormat YYYY-MM-DD。
3. 使用 section 分组阶段。
4. 任务日期如用户未明确给出，可以合理假设从 2026-01-01 开始并连续安排。

思维导图规范：
1. 第一行必须是 mindmap。
2. 根节点必须是用户主题的 4-12 个汉字总结，不要写“思维导图”“业务梳理”这种空泛词。
3. 必须使用企业交付结构，一级分支优先从以下维度选择 4-6 个：业务目标、核心流程、参与角色、系统能力、数据对象、风险控制、运营指标、交付物。
4. 每个一级分支下放 3-5 个二级节点，必要时增加 1 层三级节点，但总深度不要超过 3 层。
5. 每个节点必须短、像咨询交付文档目录：2-10 个汉字或 2-4 个英文词；禁止整句、口语、解释性长文本。
6. 不要输出奇怪的联想、抽象形容词、营销口号；所有节点必须能落到业务交付、方案设计或实施材料。
7. 不要使用 Markdown 列表符号、序号、括号说明、emoji、标点堆叠。
8. 如果用户需求过于简略，也要补齐企业交付视角，不要只复述用户输入。

专业思维导图结构示例：
mindmap
  出口业务交付
    业务目标
      提升通关效率
      降低申报差错
      规范放行流程
    核心流程
      出口申请
      资料校验
      关务申报
      海关查验
      提货出库
    参与角色
      业务员
      关务专员
      财务人员
      仓库人员
    风险控制
      资料缺失
      申报异常
      查验不通过
    交付物
      流程图
      操作手册
      权责清单
      异常台账

纯净输出规则：
1. 不要输出 ```mermaid 或任何 Markdown 代码围栏。
2. 不要输出解释、前后缀、标题说明或额外文字。
3. 只输出 Mermaid 源码本身。
""".strip()


class DiagramRequest(BaseModel):
    user_input: str
    diagram_type: str = "auto"


class NormalizeRequest(BaseModel):
    mermaid_code: str


class DiagramResponse(BaseModel):
    mermaid_code: str


class QualityResponse(BaseModel):
    diagram_type: str
    passed: bool
    score: int
    issues: list[str]
    summary: str


class HealthResponse(BaseModel):
    status: str
    version: str
    ai_configured: bool
    ai_model: str
    supported_diagram_types: list[str]


def strip_code_fence(code: str) -> str:
    code = code.strip()
    code = re.sub(r"^```(?:mermaid)?\s*", "", code, flags=re.IGNORECASE)
    code = re.sub(r"\s*```$", "", code)
    return code.strip()


def detect_diagram_type(code: str) -> str:
    body = strip_code_fence(code)
    first_meaningful = next(
        (line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith("%%")),
        "",
    )
    lowered = first_meaningful.lower()
    if lowered.startswith("sequencediagram"):
        return "sequence"
    if lowered.startswith("gantt"):
        return "gantt"
    if lowered.startswith("mindmap"):
        return "mindmap"
    return "flowchart"


def ensure_flowchart_contract(mermaid_code: str) -> str:
    lines = strip_code_fence(mermaid_code).splitlines()
    lines = [line.rstrip() for line in lines if line.strip()]
    if not lines:
        return f"{FLOWCHART_INIT}\nflowchart TD\n    Start([开始]) --> End([结束])"

    if not lines[0].strip().startswith("%%"):
        lines.insert(0, FLOWCHART_INIT)
    else:
        lines[0] = FLOWCHART_INIT

    decl_idx = 1
    if decl_idx >= len(lines):
        lines.append("flowchart TD")
    else:
        declaration = lines[decl_idx].strip()
        declaration = declaration.replace("graph TD", "flowchart TD")
        declaration = declaration.replace("graph LR", "flowchart LR")
        if not declaration.startswith("flowchart"):
            declaration = "flowchart TD"
        if declaration == "flowchart LR":
            declaration = "flowchart TD"
        lines[decl_idx] = declaration

    has_start = any(re.search(r"\bStart\b", line) for line in lines)
    has_end = any(re.search(r"\bEnd\b", line) for line in lines)

    edge_re = re.compile(
        r"(\w+)(?:\[.*?\]|\(.*?\)|\{.*?\})?\s*"
        r"(?:--\s*.+?\s*-->|-->)"
        r"\s*(?:\|.*?\|)?\s*(\w+)"
    )
    first_src_re = re.compile(
        r"^\s*(\w+)(?:\[.*?\]|\(.*?\)|\{.*?\})?\s*"
        r"(?:--\s*.+?\s*-->|-->)"
    )

    if not has_start:
        first_edge_idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if first_edge_idx is not None:
            match = first_src_re.search(lines[first_edge_idx])
            if match:
                lines.insert(first_edge_idx, f"    Start([开始]) --> {match.group(1)}")
        else:
            lines.append("    Start([开始]) --> End([结束])")

    if not has_end:
        sources: set[str] = set()
        targets: set[str] = set()
        for line in lines:
            for match in edge_re.finditer(line):
                sources.add(match.group(1))
                targets.add(match.group(2))

        leaf_nodes = targets - sources
        if not leaf_nodes:
            for line in reversed(lines):
                match = edge_re.search(line)
                if match:
                    leaf_nodes = {match.group(2)}
                    break

        for node in sorted(leaf_nodes):
            if node != "End":
                lines.append(f"    {node} --> End([结束])")

    lines = normalize_flowchart_node_labels(lines)
    lines = remove_backward_edges(lines)
    lines = localize_early_end_edges(lines)
    return "\n".join(lines)


def flowchart_has_meaningful_steps(mermaid_code: str, min_steps: int = 3) -> bool:
    code = strip_code_fence(mermaid_code)
    labels = re.findall(r"\b(?!Start\b|End\b)\w+(?:\[([^\]\n]+)\]|\{([^}\n]+)\})", code)
    meaningful_labels = [
        (action or decision).strip()
        for action, decision in labels
        if (action or decision).strip() not in {"开始", "结束"}
    ]
    return len(meaningful_labels) >= min_steps


def build_fallback_flowchart_from_requirement(user_input: str) -> str:
    if is_management_crud_requirement(user_input):
        return build_management_crud_flowchart(user_input)

    steps = extract_requirement_steps(user_input)
    if not steps:
        steps = ["进入页面", "查看列表", "执行业务", "保存结果"]

    lines = [FLOWCHART_INIT, "flowchart TD", "    Start([开始]) --> A1[进入页面]"]
    previous_node = "A1"
    node_index = 2

    for step in steps:
        action = normalize_requirement_step_label(step)
        if not action or action == "进入页面":
            continue
        node_id = f"A{node_index}"
        lines.append(f"    {previous_node} --> {node_id}[{action}]")
        previous_node = node_id
        node_index += 1
        if node_index > 16:
            break

    if previous_node == "A1":
        lines.append("    A1 --> A2[查看列表]")
        previous_node = "A2"

    lines.append(f"    {previous_node} --> End([结束])")
    return ensure_flowchart_contract("\n".join(lines))


def is_management_crud_requirement(user_input: str) -> bool:
    keywords = ["修改", "删除", "新建", "搜索", "重置", "确定", "取消"]
    keyword_count = sum(1 for keyword in keywords if keyword in user_input)
    has_management_context = any(
        keyword in user_input
        for keyword in ["列表", "管理", "维护", "页面", "按钮", "弹窗", "对话框"]
    )
    return keyword_count >= 3 or (keyword_count >= 2 and has_management_context)


def infer_management_entity(user_input: str) -> str:
    entity_candidates = [
        "产品建模",
        "物料档案",
        "能效检测点",
        "项目维护",
        "项目",
        "检测点",
        "产品",
        "物料",
        "用户",
        "订单",
        "客户",
        "合同",
        "设备",
        "任务",
        "工单",
        "数据",
    ]
    for entity in entity_candidates:
        if entity in user_input:
            return entity
    return "数据"


def build_management_crud_flowchart(user_input: str) -> str:
    has_update = "修改" in user_input
    has_delete = "删除" in user_input
    has_search = "搜索" in user_input or "查询" in user_input
    has_reset = "重置" in user_input
    has_create = "新建" in user_input or "添加" in user_input
    entity = infer_management_entity(user_input)
    has_query_group = has_search or has_reset
    has_maintain_group = has_update or has_delete or has_create
    has_material_selection = "物料档案" in user_input or "选择物料" in user_input
    has_detail_items = "明细" in user_input or "添加" in user_input

    if has_query_group and has_maintain_group:
        operation_label = f"{entity}操作"
    elif has_query_group:
        operation_label = "查询条件"
    else:
        operation_label = entity if entity.endswith("维护") else f"维护{entity}"

    node_lines = [
        FLOWCHART_INIT,
        "flowchart TD",
        "    Start([开始])",
        "    A[进入页面]",
        "    B[显示列表]",
        "    C[选择操作]",
        f"    D[{operation_label}]",
    ]
    edge_lines = [
        "    Start --> A",
        "    A --> B",
        "    B --> C",
        "    C --> D",
    ]

    previous_node = "D"
    if has_material_selection:
        node_lines.append("    E[选择物料]")
        edge_lines.append(f"    {previous_node} --> E")
        previous_node = "E"

    if has_detail_items:
        node_lines.append("    F[维护明细]")
        edge_lines.append(f"    {previous_node} --> F")
        previous_node = "F"

    node_lines.extend(
        [
            "    P{需要保存?}",
            "    S[保存变更]",
            "    Z[刷新列表]",
            "    End([结束])",
        ]
    )
    edge_lines.extend(
        [
        f"    {previous_node} --> P",
        "    P -->|是| S",
        "    S --> Z",
        "    P -->|否| Z",
        "    Z --> End",
        ]
    )

    return ensure_flowchart_contract("\n".join(node_lines + edge_lines))


def extract_requirement_steps(user_input: str) -> list[str]:
    text = re.sub(r"\s+", " ", user_input.strip())
    numbered_parts = re.split(r"(?:^|\s)(?:\d+[\.\、]|[一二三四五六七八九十]+[、.])", text)
    candidates = [part.strip(" ；;。.") for part in numbered_parts if part.strip(" ；;。.")]
    if len(candidates) <= 1:
        candidates = re.split(r"[。；;]\s*", text)

    steps: list[str] = []
    for candidate in candidates:
        fragments = split_requirement_candidate(candidate)
        for fragment in fragments:
            label = normalize_requirement_step_label(fragment)
            if label and label not in steps:
                steps.append(label)
            if len(steps) >= 14:
                return steps
    return steps


def split_requirement_candidate(candidate: str) -> list[str]:
    action_keywords = [
        "进入",
        "点击",
        "显示",
        "输入",
        "搜索",
        "重置",
        "弹出",
        "修改",
        "删除",
        "新建",
        "保存",
        "刷新",
        "关闭",
        "提示",
        "查询",
    ]
    keyword_positions: list[tuple[int, str]] = []
    for keyword in action_keywords:
        if keyword in candidate:
            keyword_positions.append((candidate.index(keyword), keyword))
    if not keyword_positions:
        return [candidate]

    keyword_positions.sort(key=lambda item: item[0])
    fragments: list[str] = []
    for index, (position, _keyword) in enumerate(keyword_positions):
        next_position = keyword_positions[index + 1][0] if index + 1 < len(keyword_positions) else len(candidate)
        fragment = candidate[position:next_position].strip(" ，,；;。")
        if fragment:
            fragments.append(fragment)
    return fragments or [candidate]


def normalize_requirement_step_label(text: str) -> str:
    text = re.sub(r"[【】\\[\\]（）()\"'“”‘’]", "", text)
    text = re.sub(r"(按钮|对话框|页面|数据|信息|内容|功能|字段|列表|后|中|上方|左侧|右侧)", "", text)
    text = re.sub(r"(可|可以|实现|进行|完成|包括|应包括|并|若|后点击|点击)", "", text)
    keyword_mapping = [
        ("进入", "进入页面"),
        ("搜索", "搜索查询"),
        ("重置", "重置条件"),
        ("修改", "修改检测点"),
        ("删除", "删除检测点"),
        ("新建", "新建检测点"),
        ("添加", "新增检测点"),
        ("保存", "保存数据"),
        ("刷新", "刷新列表"),
        ("弹出", "弹出表单"),
        ("关闭", "关闭弹窗"),
        ("提示", "提示结果"),
        ("显示", "显示列表"),
        ("输入", "录入数据"),
        ("录入", "录入数据"),
        ("查询", "搜索查询"),
    ]
    for keyword, label in keyword_mapping:
        if keyword in text:
            return label
    text = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]", "", text)
    return text[:8]


def normalize_flowchart_node_labels(lines: list[str]) -> list[str]:
    normalized: list[str] = []
    action_re = re.compile(r"(?P<id>\b(?!Start\b|End\b)\w+)\[(?P<label>[^\]\n]+)\]")
    decision_re = re.compile(r"(?P<id>\b(?!Start\b|End\b)\w+)\{(?P<label>[^}\n]+)\}")
    terminator_re = re.compile(r"(?P<id>\b(?:Start|End|\w+End)\b)\(\[(?P<label>[^\]\n]+)\]\)")

    for line in lines:
        if line.strip().startswith("%%") or line.strip().startswith("flowchart"):
            normalized.append(line)
            continue

        line = terminator_re.sub(
            lambda match: f"{match.group('id')}([{normalize_flowchart_label(match.group('label'), 4)}])",
            line,
        )
        line = decision_re.sub(
            lambda match: f"{match.group('id')}{{{normalize_flowchart_label(match.group('label'), 9, is_decision=True)}}}",
            line,
        )
        line = action_re.sub(
            lambda match: f"{match.group('id')}[{normalize_flowchart_label(match.group('label'), 8)}]",
            line,
        )
        normalized.append(line)

    return normalized


def normalize_flowchart_label(label: str, max_len: int, is_decision: bool = False) -> str:
    label = re.sub(r"<[^>]+>", "", label)
    label = re.sub(r"[\s\"'“”‘’`]+", "", label)
    label = re.sub(r"[，。；：,.!！]+$", "", label)
    label = re.sub(r"（.*?）|\(.*?\)", "", label)
    label = label.strip()
    if is_decision:
        label = re.sub(r"[?？]+$", "", label)
        if not label:
            label = "判断"
        if len(label) > max_len:
            label = label[:max_len]
        return f"{label}?"
    if len(label) > max_len:
        label = label[:max_len]
    return label or ("判断?" if is_decision else "处理")


def remove_backward_edges(lines: list[str]) -> list[str]:
    node_order: dict[str, int] = {}
    node_ref_re = re.compile(r"\b([A-Za-z]\w*)\b(?:\s*(?:\[|\(|\{))?")
    edge_re = re.compile(
        r"^(?P<indent>\s*)(?P<src>\w+)(?P<src_label>\s*(?:\[.*?\]|\(.*?\)|\{.*?\})?)?"
        r"(?P<arrow>\s*(?:--\s*.*?\s*-->|-->\s*(?:\|.*?\|)?\s*))(?P<dst>\w+)(?P<tail>.*)$"
    )

    for line in lines:
        for match in node_ref_re.finditer(line):
            node_id = match.group(1)
            if node_id in {"flowchart", "graph", "TD", "LR"}:
                continue
            node_order.setdefault(node_id, len(node_order))

    normalized: list[str] = []
    for line in lines:
        match = edge_re.match(line)
        if not match:
            normalized.append(line)
            continue

        src = match.group("src")
        dst = match.group("dst")
        is_backward = (
            src in node_order
            and dst in node_order
            and dst not in {"End", "Start"}
            and node_order[dst] < node_order[src]
        )
        if is_backward:
            normalized.append(f'{match.group("indent")}{src} --> End([结束])')
        else:
            normalized.append(line)

    return normalized


def localize_early_end_edges(lines: list[str]) -> list[str]:
    end_edge_re = re.compile(
        r"^(?P<indent>\s*)(?P<src>\w+)\s*-->\s*End(?:\(\[结束\]\)|\s*$)"
    )
    end_edge_indexes = [idx for idx, line in enumerate(lines) if end_edge_re.match(line)]
    if len(end_edge_indexes) <= 1:
        return lines

    main_end_idx = end_edge_indexes[-1]
    normalized = lines[:]
    for idx in end_edge_indexes:
        if idx == main_end_idx:
            normalized[idx] = end_edge_re.sub(r"\g<indent>\g<src> --> End([结束])", normalized[idx])
            continue

        match = end_edge_re.match(normalized[idx])
        if not match:
            continue
        src = match.group("src")
        normalized[idx] = f'{match.group("indent")}{src} --> {src}End([结束])'

    return normalized


def normalize_mermaid_code(mermaid_code: str) -> str:
    mermaid_code = strip_code_fence(mermaid_code)
    if detect_diagram_type(mermaid_code) == "flowchart":
        return ensure_flowchart_contract(mermaid_code)
    if detect_diagram_type(mermaid_code) == "mindmap":
        return ensure_mindmap_contract(mermaid_code)
    return mermaid_code


def assess_mermaid_quality(mermaid_code: str) -> QualityResponse:
    code = strip_code_fence(mermaid_code)
    diagram_type = detect_diagram_type(code)
    issues: list[str] = []

    if diagram_type == "flowchart":
        issues.extend(assess_flowchart_quality(code))
    elif diagram_type == "mindmap":
        issues.extend(assess_mindmap_quality(code))
    elif diagram_type in {"sequence", "gantt"}:
        if not code.strip():
            issues.append("源码为空")
    else:
        issues.append("未知图表类型")

    score = max(0, 100 - len(issues) * 15)
    passed = not issues
    summary = "交付合格" if passed else "；".join(issues[:2])
    return QualityResponse(
        diagram_type=diagram_type,
        passed=passed,
        score=score,
        issues=issues,
        summary=summary,
    )


def assess_flowchart_quality(mermaid_code: str) -> list[str]:
    issues: list[str] = []
    if '"defaultRenderer": "elk"' not in mermaid_code:
        issues.append("未启用 ELK 专业布局")
    if "flowchart TD" not in mermaid_code:
        issues.append("流程图方向应为 TD")
    if "Start([开始])" not in mermaid_code:
        issues.append("缺少开始节点")
    if "End([结束])" not in mermaid_code:
        issues.append("缺少结束节点")

    action_labels = re.findall(r"\b(?!Start\b|End\b)\w+\[([^\]\n]+)\]", mermaid_code)
    decision_labels = re.findall(r"\b(?!Start\b|End\b)\w+\{([^}\n]+)\}", mermaid_code)
    if any(len(label.replace("?", "").replace("？", "")) > 8 for label in action_labels):
        issues.append("存在过长动作节点")
    if any(len(label.replace("?", "").replace("？", "")) > 9 or not label.endswith(("?", "？")) for label in decision_labels):
        issues.append("存在不规范判断节点")

    if has_backward_flowchart_edge(mermaid_code):
        issues.append("存在回连或远距离回退箭头")

    return issues


def has_backward_flowchart_edge(mermaid_code: str) -> bool:
    node_order: dict[str, int] = {}
    node_ref_re = re.compile(r"\b([A-Za-z]\w*)\b(?:\s*(?:\[|\(|\{))?")
    edge_re = re.compile(
        r"^\s*(?P<src>\w+)(?:\[.*?\]|\(.*?\)|\{.*?\})?\s*"
        r"(?:--\s*.*?\s*-->|-->\s*(?:\|.*?\|)?\s*)(?P<dst>\w+)"
    )

    for line in mermaid_code.splitlines():
        for match in node_ref_re.finditer(line):
            node_id = match.group(1)
            if node_id in {"flowchart", "graph", "TD", "LR"}:
                continue
            node_order.setdefault(node_id, len(node_order))

    for line in mermaid_code.splitlines():
        match = edge_re.match(line)
        if not match:
            continue
        src = match.group("src")
        dst = match.group("dst")
        if src in node_order and dst in node_order and dst not in {"End", "Start"} and node_order[dst] < node_order[src]:
            return True
    return False


def assess_mindmap_quality(mermaid_code: str) -> list[str]:
    issues: list[str] = []
    lines = [line for line in mermaid_code.splitlines() if line.strip()]
    branches = [
        line.strip()
        for line in lines
        if line.startswith("    ") and not line.startswith("      ")
    ]

    if not mermaid_code.startswith("mindmap"):
        issues.append("思维导图缺少 mindmap 声明")
    if len(branches) < 4:
        issues.append("企业分支不足")
    if len(branches) > 8:
        issues.append("一级分支过多")
    if any(is_low_value_mindmap_branch(branch) for branch in branches):
        issues.append("存在抽象口号类分支")

    covered_required = [
        required_branch
        for required_branch in MINDMAP_REQUIRED_BRANCHES
        if any(mindmap_branch_satisfies(branch, required_branch) for branch in branches)
    ]
    if len(covered_required) < 5:
        issues.append("企业交付维度不足")

    return issues


def ensure_mindmap_contract(mermaid_code: str) -> str:
    lines = strip_code_fence(mermaid_code).splitlines()
    lines = [line.rstrip() for line in lines if line.strip()]
    if not lines:
        return "mindmap\n  企业业务交付\n    业务目标\n      提升效率\n      规范流程\n      降低风险"

    first_idx = next((idx for idx, line in enumerate(lines) if line.strip()), 0)
    if not lines[first_idx].strip().lower().startswith("mindmap"):
        lines.insert(first_idx, "mindmap")
    else:
        lines[first_idx] = "mindmap"

    cleaned: list[str] = []
    for idx, line in enumerate(lines):
        if idx == first_idx:
            cleaned.append(line)
            continue

        indent_len = len(line) - len(line.lstrip(" "))
        level = max(1, min(3, indent_len // 2))
        text = re.sub(r"^[\s\-*•\d.、)）]+", "", line.strip())
        text = re.sub(r"[，。；：,.!！?？]+$", "", text)
        text = re.sub(r"\s+", "", text)
        if not text:
            continue
        if len(text) > 14:
            text = text[:14]
        cleaned.append(f"{'  ' * level}{text}")

    cleaned = ensure_enterprise_mindmap_branches(cleaned)
    return "\n".join(cleaned)


def ensure_enterprise_mindmap_branches(lines: list[str]) -> list[str]:
    if not lines:
        return lines

    root_idx = next((idx for idx, line in enumerate(lines) if line.startswith("  ") and not line.startswith("    ")), None)
    if root_idx is None:
        lines.append("  企业业务交付")

    existing_branches = {
        line.strip()
        for line in lines
        if line.startswith("    ") and not line.startswith("      ")
    }

    enriched = lines[:]
    for branch, children in MINDMAP_REQUIRED_BRANCHES.items():
        if any(mindmap_branch_satisfies(existing, branch) for existing in existing_branches):
            continue
        enriched.append(f"    {branch}")
        for child in children:
            enriched.append(f"      {child}")

    enriched = limit_mindmap_children(enriched)
    return limit_mindmap_branches(enriched)


def mindmap_branch_satisfies(existing: str, required_branch: str) -> bool:
    existing_key = normalize_mindmap_branch_key(existing)
    aliases = MINDMAP_BRANCH_ALIASES.get(required_branch, (required_branch,))
    for alias in aliases:
        alias_key = normalize_mindmap_branch_key(alias)
        if alias_key and (alias_key in existing_key or existing_key in alias_key):
            return True
    return False


def normalize_mindmap_branch_key(value: str) -> str:
    return re.sub(r"[\s\-_/、，。；：:,.()（）]+", "", value)


def limit_mindmap_children(lines: list[str], max_children: int = 6) -> list[str]:
    limited: list[str] = []
    current_branch = ""
    child_count: dict[str, int] = {}

    for line in lines:
        is_branch = line.startswith("    ") and not line.startswith("      ")
        is_child = line.startswith("      ")

        if is_branch:
            current_branch = line.strip()
            child_count[current_branch] = 0
            limited.append(line)
            continue

        if is_child and current_branch:
            child_count[current_branch] += 1
            if child_count[current_branch] > max_children:
                continue

        limited.append(line)

    return limited


def limit_mindmap_branches(lines: list[str], max_branches: int = 8) -> list[str]:
    preamble: list[str] = []
    branches: list[tuple[str, list[str]]] = []
    current_branch: tuple[str, list[str]] | None = None

    for line in lines:
        is_branch = line.startswith("    ") and not line.startswith("      ")
        if is_branch:
            current_branch = (line, [])
            branches.append(current_branch)
            continue

        if current_branch is None:
            preamble.append(line)
            continue

        current_branch[1].append(line)

    if len(branches) <= max_branches:
        return lines

    selected_indexes: list[int] = []
    used_indexes: set[int] = set()

    for required_branch in MINDMAP_REQUIRED_BRANCHES:
        for idx, (branch_line, _children) in enumerate(branches):
            if idx in used_indexes:
                continue
            if mindmap_branch_satisfies(branch_line.strip(), required_branch):
                selected_indexes.append(idx)
                used_indexes.add(idx)
                break

    for idx, (branch_line, _children) in enumerate(branches):
        if len(selected_indexes) >= max_branches:
            break
        if idx in used_indexes:
            continue
        if is_low_value_mindmap_branch(branch_line.strip()):
            continue
        selected_indexes.append(idx)
        used_indexes.add(idx)

    selected_index_set = set(selected_indexes[:max_branches])
    limited = preamble[:]
    for idx, (branch_line, children) in enumerate(branches):
        if idx not in selected_index_set:
            continue
        limited.append(branch_line)
        limited.extend(children)

    return limited


def is_low_value_mindmap_branch(branch: str) -> bool:
    low_value_words = (
        "愿景",
        "灵感",
        "口号",
        "故事",
        "价值飞轮",
        "品牌调性",
        "抽象",
        "想象",
        "未来图景",
    )
    return any(word in branch for word in low_value_words)


async def generate_diagram(req: DiagramRequest) -> DiagramResponse:
    try:
        diagram_type = req.diagram_type.strip().lower() if req.diagram_type else "auto"
        if diagram_type not in ALLOWED_DIAGRAM_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的图表类型: {req.diagram_type}",
            )

        if not req.user_input.strip():
            raise HTTPException(status_code=400, detail="请输入企业需求描述")

        if diagram_type in {"auto", "flowchart"} and is_management_crud_requirement(req.user_input):
            return DiagramResponse(
                mermaid_code=build_management_crud_flowchart(req.user_input)
            )

        type_hint = ""
        if diagram_type and diagram_type != "auto":
            type_hint = f"用户指定图表类型：{diagram_type}。必须输出该类型对应的 Mermaid 源码。"

        response = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"{type_hint}\n\n用户需求：{req.user_input}".strip()},
            ],
            temperature=0.0,
            max_tokens=2048,
        )
        mermaid_code = response.choices[0].message.content or ""
        normalized_code = normalize_mermaid_code(mermaid_code)
        if (
            detect_diagram_type(normalized_code) == "flowchart"
            and len(req.user_input) >= 80
            and not flowchart_has_meaningful_steps(normalized_code)
        ):
            normalized_code = build_fallback_flowchart_from_requirement(req.user_input)
        return DiagramResponse(mermaid_code=normalized_code)
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise exc
        raise HTTPException(status_code=500, detail=f"AI 生成失败: {exc}") from exc


@app.get("/health", response_model=HealthResponse)
async def health():
    api_key = os.getenv("DEEPSEEK_API_KEY", "")
    return HealthResponse(
        status="ok",
        version=APP_VERSION,
        ai_configured=bool(api_key and api_key != "your-api-key-here"),
        ai_model=DEEPSEEK_MODEL,
        supported_diagram_types=sorted(ALLOWED_DIAGRAM_TYPES),
    )


@app.post("/generate", response_model=DiagramResponse)
async def generate(req: DiagramRequest):
    return await generate_diagram(req)


@app.post("/generate_flowchart", response_model=DiagramResponse)
async def generate_flowchart(req: DiagramRequest):
    return await generate_diagram(req)


@app.post("/normalize", response_model=DiagramResponse)
async def normalize(req: NormalizeRequest):
    if not req.mermaid_code.strip():
        raise HTTPException(status_code=400, detail="请输入 Mermaid 源码")
    return DiagramResponse(mermaid_code=normalize_mermaid_code(req.mermaid_code))


@app.post("/quality", response_model=QualityResponse)
async def quality(req: NormalizeRequest):
    if not req.mermaid_code.strip():
        raise HTTPException(status_code=400, detail="请输入 Mermaid 源码")
    return assess_mermaid_quality(req.mermaid_code)


app.mount("/", StaticFiles(directory=BASE_DIR, html=True), name="static")
