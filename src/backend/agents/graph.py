from langgraph.graph import END, StateGraph

from backend.agents.nodes.grounding import analyze_node, gather_node, respond_node, route_evidence
from backend.agents.state import AgentState


def build_graph(checkpointer=None) -> StateGraph:
    """analyze → gather → respond. Không node nào đoán loại câu hỏi trước khi có dữ liệu: `analyze` chỉ áp
    luật cứng (câu hỏi giống chỉ thị), `gather` lấy lộ trình + tài liệu, `respond` chọn loại câu trả lời
    sau khi thấy căn cứ. Mỗi bước là một node thật nên LangGraph stream/trace được từng bước."""
    graph = StateGraph(AgentState)
    graph.add_node("analyze", analyze_node)
    graph.add_node("gather", gather_node)
    graph.add_node("respond", respond_node)
    graph.set_entry_point("analyze")
    graph.add_conditional_edges("analyze", lambda state: END if state.get("answer_status") else "gather")
    graph.add_conditional_edges("gather", route_evidence, {"end": END, "respond": "respond"})
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)


agent = build_graph()
