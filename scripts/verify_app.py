from pathlib import Path
import os
import sys

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from app import app, build_fallback_flowchart_from_requirement, flowchart_has_meaningful_steps, normalize_mermaid_code


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def verify_health(client: TestClient) -> None:
    response = client.get("/health")
    assert_true(response.status_code == 200, "health endpoint should return 200")
    payload = response.json()
    assert_true(payload["status"] == "ok", "health status should be ok")
    assert_true(payload["ai_model"], "health should expose configured AI model")
    assert_true("flowchart" in payload["supported_diagram_types"], "flowchart should be supported")
    assert_true("mindmap" in payload["supported_diagram_types"], "mindmap should be supported")


def verify_static_page(client: TestClient) -> None:
    response = client.get("/")
    assert_true(response.status_code == 200, "home page should return 200")
    text = response.text
    assert_true("cppideis Pro" in text, "home page should expose Pro workspace")
    assert_true("复制 Draw.io 源码" in text, "home page should expose Draw.io copy action")
    assert_true("下载源码" in text, "home page should expose Mermaid source download")
    assert_true("zoomInBtn" in text, "home page should expose preview zoom controls")
    assert_true("思维导图" in text, "home page should expose mindmap mode")
    assert_true("规范化" in text, "home page should expose source normalization action")
    assert_true("normalizeSourceForExport" in text, "export actions should normalize source before delivery")
    assert_true("qualityStatus" in text, "home page should expose delivery quality status")
    assert_true("/quality" in text, "home page should call delivery quality endpoint")
    assert_true("straightenRenderedSvg" in text, "home page should straighten rendered flowchart arrows")
    assert_true("drawCenteredFlowchartArrows" in text, "home page should draw centered flowchart arrows")
    assert_true("custom-flowchart-arrow" in text, "flowchart arrows should use centered custom SVG heads")
    assert_true("roundSvgPathCoordinates" in text, "home page should snap SVG paths to whole pixels")
    assert_true("straightenSvgPathSegments" in text, "home page should remove tiny path jitter segments")
    assert_true("规范化源码已复制" in text, "Draw.io copy should deliver normalized source")
    assert_true("规范化源码已开始下载" in text, "source download should deliver normalized source")


def verify_static_page_independent_of_cwd(client: TestClient) -> None:
    original_cwd = Path.cwd()
    try:
        os.chdir(ROOT_DIR / "scripts")
        response = client.get("/")
        assert_true(response.status_code == 200, "home page should not depend on process cwd")
        assert_true("cppideis Pro" in response.text, "home page should still serve app shell outside project cwd")
    finally:
        os.chdir(original_cwd)


def verify_request_validation(client: TestClient) -> None:
    response = client.post("/generate", json={"user_input": "测试", "diagram_type": "badtype"})
    assert_true(response.status_code == 400, "bad diagram type should return 400")

    response = client.post("/generate", json={"user_input": "", "diagram_type": "flowchart"})
    assert_true(response.status_code == 400, "empty user input should return 400")

    response = client.post("/normalize", json={"mermaid_code": ""})
    assert_true(response.status_code == 400, "empty Mermaid source should return 400")


def verify_deploy_assets() -> None:
    env_example = (ROOT_DIR / ".env.example").read_text(encoding="utf-8")
    render_yaml = (ROOT_DIR / "render.yaml").read_text(encoding="utf-8")
    dockerfile = (ROOT_DIR / "Dockerfile").read_text(encoding="utf-8")
    procfile = (ROOT_DIR / "Procfile").read_text(encoding="utf-8")

    for key in ["DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL"]:
        assert_true(key in env_example, f".env.example should document {key}")
        assert_true(key in render_yaml, f"render.yaml should configure {key}")

    assert_true("healthCheckPath: /health" in render_yaml, "Render deployment should use /health")
    assert_true("uvicorn app:app" in dockerfile, "Dockerfile should start uvicorn")
    assert_true("uvicorn app:app" in procfile, "Procfile should start uvicorn")


def verify_normalize_endpoint(client: TestClient) -> None:
    raw = """flowchart TD
Start([开始]) --> A[提交出口业务申请并同步填写全部贸易单证]
A --> B{系统是否已经完成全部资料校验并且没有任何异常?}
B -->|否| C1[退回业务人员补齐资料并重新提交]
C1 --> B
B -->|是| End([结束])
"""
    response = client.post("/normalize", json={"mermaid_code": raw})
    assert_true(response.status_code == 200, "normalize endpoint should return 200")
    normalized = response.json()["mermaid_code"]
    assert_true("提交出口业务申请并同步填写全部贸易单证" not in normalized, "normalize endpoint should shorten long flowchart labels")
    assert_true("C1 --> B" not in normalized, "normalize endpoint should remove backward edges")


def verify_quality_endpoint(client: TestClient) -> None:
    good_flowchart = normalize_mermaid_code("""flowchart TD
Start([开始]) --> A[出口申请]
A --> B[资料校验]
B --> C{资料完整?}
C -->|否| C1[退回补齐]
C1 --> C1End([结束])
C -->|是| End([结束])
""")
    response = client.post("/quality", json={"mermaid_code": good_flowchart})
    assert_true(response.status_code == 200, "quality endpoint should return 200")
    payload = response.json()
    assert_true(payload["passed"] is True, "normalized flowchart should pass quality")
    assert_true(payload["summary"] == "交付合格", "passing diagram should have delivery summary")

    weak_mindmap = """mindmap
  出口业务
    愿景故事
      改变世界
    灵感联想
      星辰大海
"""
    response = client.post("/quality", json={"mermaid_code": weak_mindmap})
    assert_true(response.status_code == 200, "quality endpoint should handle weak mindmap")
    payload = response.json()
    assert_true(payload["passed"] is False, "weak mindmap should not pass quality")
    assert_true(payload["issues"], "weak mindmap should report quality issues")


def verify_flowchart_normalization() -> None:
    raw = """flowchart TD
Start([开始]) --> A[申请]
A --> B[校验]
B --> C{完整?}
C -->|否| C1[补资料]
C1 --> B
C -->|是| D[审核]
D --> End([结束])
"""
    normalized = normalize_mermaid_code(raw)
    assert_true('"defaultRenderer": "elk"' in normalized, "flowchart should force ELK renderer")
    assert_true("C1 --> B" not in normalized, "backward edge should be removed")
    assert_true("C1 --> C1End([结束])" in normalized, "early ending should be localized")
    assert_true(normalized.count("End([结束])") >= 1, "flowchart should include ending nodes")


def verify_flowchart_label_normalization() -> None:
    raw = """flowchart TD
Start([开始]) --> A[提交出口业务申请并同步填写全部贸易单证]
A --> B{系统是否已经完成全部资料校验并且没有任何异常?}
B -->|是| C[进入关务申报放行流程]
B -->|否| C1[退回业务人员补齐资料并重新提交]
C1 --> End([结束])
C --> End([结束])
"""
    normalized = normalize_mermaid_code(raw)
    assert_true("提交出口业务申请并同步填写全部贸易单证" not in normalized, "long action label should be shortened")
    assert_true("系统是否已经完成全部资料校验并且没有任何异常" not in normalized, "long decision label should be shortened")
    assert_true("A[提交出口业务申请]" in normalized, "action node should keep a compact business label")
    assert_true("B{系统是否已经完成全?}" in normalized, "decision node should keep a compact question label")


def verify_long_requirement_fallback_flowchart() -> None:
    requirement = """
1.进入双碳管理系统主界面，点击左侧智造双碳-能效预警标签，进入能效预警页面，实现能效预警管理数据列表显示，数据列表显示内容应包括编号、检测点名称、检测点地址、实时功率、实时电压状态、上报时间、备注、修改和删除按钮。
2.点击修改按钮后弹出修改能效检测点对话框，对话框中可修改检测点名称、检测点地址、实时功率、实时电压、状态、备注，修改完成后点击确定按钮可保存修改内容并刷新数据列表。
3.数据列表上方搜索框中输入检测点名称、检测点地址、状态后点击搜索按钮，可实现按搜索条件模糊查询并刷新列表数据，点击重置按钮可清空输入的查询条件。
4.数据列表上方显示新建按钮，点击新建按钮后，在弹出的添加能效检测点对话框中输入检测点名称、检测点地址、实时功率、实时电压、状态、备注后点击确定按钮可新建数据并提示新建成功。
"""
    fallback = build_fallback_flowchart_from_requirement(requirement)
    assert_true(flowchart_has_meaningful_steps(fallback, min_steps=6), "long requirement fallback should produce meaningful flowchart steps")
    for label in ["进入页面", "显示列表", "选择操作", "能效检测点操作", "刷新列表"]:
        assert_true(label in fallback, f"fallback flowchart should include step: {label}")
    for decision in ["需要保存?"]:
        assert_true(decision in fallback, f"fallback flowchart should include decision: {decision}")
    assert_true("-->|是|" in fallback, "fallback flowchart should use Chinese yes branch labels")
    assert_true("-->|否|" in fallback, "fallback flowchart should use Chinese no branch labels")
    assert_true("-->|true|" not in fallback and "-->|false|" not in fallback, "fallback flowchart should avoid raw boolean labels")
    assert_true("C[选择操作]" in fallback, "fallback flowchart should use an operation selector step")
    assert_true("D[能效检测点操作]" in fallback, "fallback flowchart should summarize table actions into one operation step")
    assert_true("Z --> End" in fallback, "fallback flowchart should have one final ending edge")
    assert_true("ZSEnd" not in fallback and "ZUEnd" not in fallback, "fallback flowchart should avoid repeated visible end nodes")
    assert_true("C -->|搜索|" not in fallback, "fallback flowchart should avoid five-way fan-out from one node")
    assert_true("C -->|修改|" not in fallback, "fallback flowchart should avoid five-way fan-out from one node")
    assert_true("classDef merge" not in fallback, "fallback flowchart should avoid hidden merge-node detours")
    assert_true("-->|search|" not in fallback, "fallback flowchart should avoid wide English fan-out labels")
    assert_true("DSearch" not in fallback and "GCreate" not in fallback, "fallback flowchart should avoid sequential decision chain")
    assert_true("查询的" not in fallback, "fallback flowchart should avoid fragmentary labels")
    assert_true("保存变更" in fallback, "fallback flowchart should include the summarized save step")
    assert_true("Start([开始]) --> End([结束])" not in fallback, "long requirement fallback should not collapse to start-end")

    project_requirement = "进入项目维护管理页面，显示项目列表，列表包含项目名称、负责人、开始日期、结束日期、项目状态，并支持修改和删除按钮。"
    project_flowchart = build_fallback_flowchart_from_requirement(project_requirement)
    assert_true("项目维护" in project_flowchart, "fallback flowchart should infer project maintenance entity from requirement")

    product_requirement = "进入产品建模页面，显示产品建模列表，支持修改、删除、新建、搜索、重置，修改和新建时需要选择物料档案并维护产品建模明细。"
    product_flowchart = build_fallback_flowchart_from_requirement(product_requirement)
    assert_true("产品建模操作" in product_flowchart, "fallback flowchart should infer product modeling entity")
    assert_true("选择物料" in product_flowchart, "fallback flowchart should keep material selection step")
    assert_true("维护明细" in product_flowchart, "fallback flowchart should keep detail maintenance step")
    assert_true("数据操作" not in product_flowchart, "fallback flowchart should not collapse complex entity to data operation")


def verify_non_flowchart_preserved() -> None:
    mindmap = """mindmap
  企业蓝图
    业务流程
      需求输入
"""
    normalized = normalize_mermaid_code(mindmap)
    assert_true(normalized.startswith("mindmap"), "mindmap should stay mindmap")
    assert_true("flowchart TD" not in normalized, "mindmap should not be converted to flowchart")


def verify_mindmap_normalization() -> None:
    raw = """```mermaid
mindmap
  企业交付平台：这是一个很长很长的说明文字，应该被清理
    - 业务目标：提升企业内部流程图绘制效率。
      1. 减少重复劳动，沉淀模板资产。
```"""
    normalized = normalize_mermaid_code(raw)
    assert_true(normalized.startswith("mindmap"), "mindmap should keep mindmap heading")
    assert_true("```" not in normalized, "mindmap fence should be stripped")
    assert_true("-" not in normalized, "mindmap list bullets should be removed")
    assert_true("。" not in normalized, "mindmap sentence punctuation should be removed")


def verify_enterprise_mindmap_branches() -> None:
    raw = """mindmap
  出口业务
    核心流程
      出口申请
      资料校验
"""
    normalized = normalize_mermaid_code(raw)
    for branch in ["业务目标", "核心流程", "参与角色", "系统能力", "风险控制", "交付物"]:
        assert_true(branch in normalized, f"mindmap should include enterprise branch: {branch}")

    child_counts: dict[str, int] = {}
    current_branch = ""
    for line in normalized.splitlines():
        if line.startswith("    ") and not line.startswith("      "):
            current_branch = line.strip()
            child_counts[current_branch] = 0
        elif line.startswith("      ") and current_branch:
            child_counts[current_branch] += 1

    assert_true(
        all(count <= 6 for count in child_counts.values()),
        "mindmap branch should not over-expand beyond enterprise review readability",
    )


def verify_mindmap_branch_aliases() -> None:
    raw = """mindmap
  出口业务
    核心业务目标
      提升通关效率
    数字化核心流程
      出口申请
    参与角色与权责
      业务员
    关键系统能力
      单证校验
    风险管控与合规
      申报异常
    数据与文档中心
      操作手册
"""
    normalized = normalize_mermaid_code(raw)
    branch_lines = [
        line.strip()
        for line in normalized.splitlines()
        if line.startswith("    ") and not line.startswith("      ")
    ]
    assert_true("业务目标" not in branch_lines, "aliased business goal branch should not be duplicated")
    assert_true("核心流程" not in branch_lines, "aliased process branch should not be duplicated")
    assert_true("参与角色" not in branch_lines, "aliased role branch should not be duplicated")
    assert_true("系统能力" not in branch_lines, "aliased capability branch should not be duplicated")
    assert_true("风险控制" not in branch_lines, "aliased risk branch should not be duplicated")
    assert_true("交付物" not in branch_lines, "aliased deliverable branch should not be duplicated")


def verify_mindmap_prioritizes_enterprise_branches() -> None:
    raw = """mindmap
  出口业务
    愿景故事
      打造未来体验
    灵感联想
      星辰大海
    价值飞轮
      无限增长
    品牌调性
      高端科技
    未来图景
      全球领先
    抽象能力
      连接一切
    想象空间
      无限延展
    口号表达
      改变世界
    核心业务目标
      提升通关效率
    数字化核心流程
      出口申请
"""
    normalized = normalize_mermaid_code(raw)
    branch_lines = [
        line.strip()
        for line in normalized.splitlines()
        if line.startswith("    ") and not line.startswith("      ")
    ]
    assert_true(len(branch_lines) <= 8, "mindmap should keep a reviewable number of top-level branches")
    for branch in ["参与角色", "系统能力", "数据对象", "风险控制", "运营指标", "交付物"]:
        assert_true(branch in branch_lines, f"mindmap should preserve enterprise branch: {branch}")
    assert_true("愿景故事" not in branch_lines, "low-value mindmap branch should be pruned")
    assert_true("价值飞轮" not in branch_lines, "abstract mindmap branch should be pruned")


def main() -> None:
    client = TestClient(app)
    verify_health(client)
    verify_static_page(client)
    verify_static_page_independent_of_cwd(client)
    verify_request_validation(client)
    verify_deploy_assets()
    verify_normalize_endpoint(client)
    verify_quality_endpoint(client)
    verify_flowchart_normalization()
    verify_flowchart_label_normalization()
    verify_long_requirement_fallback_flowchart()
    verify_non_flowchart_preserved()
    verify_mindmap_normalization()
    verify_enterprise_mindmap_branches()
    verify_mindmap_branch_aliases()
    verify_mindmap_prioritizes_enterprise_branches()
    print("verify_app: ok")


if __name__ == "__main__":
    main()
