import types

from test_api import client, login  # noqa: F401  (also sets up the environment)

import rag


def test_chat_sends_each_question_to_the_right_tool(client):  # noqa: F811
    h = login(client, "asha")

    def replies(*texts):
        queue = list(texts)
        rag._client.models.generate_content = lambda **kw: types.SimpleNamespace(text=queue.pop(0))
        return client.post("/chat", headers=h, json={"question": "q"}).json()

    data = replies("DATA", "SELECT count(*) FROM employees")
    assert data["tool"] == "data" and data["rows"] == [[16]]
    docs = replies("DOCUMENTS")
    assert docs["tool"] == "documents" and docs["answer"] == "Upload a PDF first."
    assert client.post("/chat", json={"question": "q"}).status_code == 401


def test_citations_to_the_same_page_are_merged():
    sources = [{"source": "a.pdf", "page": 25, "text": "one"},
               {"source": "a.pdf", "page": 2, "text": "two"},
               {"source": "a.pdf", "page": 25, "text": "three"}]
    text, used = rag.keep_cited("X [1, 3]. Y [2]. Z [3].", sources)
    assert text == "X [1]. Y [2]. Z [1]."
    assert [s["page"] for s in used] == [25, 2] and used[0]["text"] == "one\n...\nthree"
