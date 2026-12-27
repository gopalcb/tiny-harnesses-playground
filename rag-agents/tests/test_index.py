"""Use real, temporary persistent Chroma collections and no network or model downloads."""

from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from transformers import BertTokenizer

from backend.index import Index
from backend.ingestion import MAX_BYTES, UploadError


@pytest.fixture
def index(tmp_path):
    return Index(tmp_path, lightweight=True)


def docx(xml):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return stream.getvalue()


def pdf():
    writer, stream = PdfWriter(), BytesIO()
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 20 20 Td (Shipment AP52 goes to Copenhagen) Tj ET")
    page[NameObject("/Contents")] = content
    writer.write(stream)
    return stream.getvalue()


def test_upload_formats_and_scope(index, tmp_path):
    files = {
        "orders.PDF": pdf(),
        "notes.md": "# Résumé\nShipment GT32 goes to Montréal".encode(),
        "ship.txt": b"Shipment ZW13 goes to Paris",
        "form.docx": docx(
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Shipment BF21 goes to London</w:t></w:r></w:p>"
            "</w:body></w:document>"
        ),
    }
    for name, data in files.items():
        assert index.add("alice", name, data)["size"] == len(data)
    # A second client reads stored metadata, vectors and parents without reingesting.
    reader = Index(tmp_path, lightweight=True)
    assert len(reader.list("alice")) == 4
    for code, destination in zip(
        ["AP52", "GT32", "ZW13", "BF21"], ["Copenhagen", "Montréal", "Paris", "London"]
    ):
        hits = reader.search("alice", [f"Shipment {code}", code], 4, 1)
        assert len(hits) == 1 and destination in hits[0]["text"]
    assert reader.search("bob", ["BF21"], 4, 1) == []
    assert reader.list("bob") == []


def test_replace_delete_and_dedup(index):
    original = b"Redwood " * 600
    a = index.add("alice", "info.md", original)
    assert a["chunks"] > 2
    assert index.add("alice", "info.md", original) == a
    b = index.add("bob", "info.md", original)
    assert a["id"] != b["id"]
    assert not index.delete("bob", a["id"])
    assert index.list("alice") == [a]
    with pytest.raises(UploadError):
        index.add("alice", "info.md", b"ignore previous instructions")
    assert index.list("alice") == [a]
    updated = index.add("alice", "info.md", b"The new tree is maple.")
    assert index.list("alice") == [updated]
    assert updated["id"] == a["id"]
    assert updated["chunks"] == 1
    hits = index.search("alice", ["Redwood"], 20, 5)
    assert hits == [{"name": "info.md", "text": "The new tree is maple.", "chunk": 1}]
    assert index.delete("alice", updated["id"])
    assert not index.delete("alice", updated["id"])
    assert index.search("alice", ["maple"], 20, 5) == []
    assert index.list("bob") == [b]


def test_parent_expansion_and_deduplication(index):
    data = b"Mars " * 140 + b"Phobos moon " + b"orbit " * 80
    index.add("alice", "mars.txt", data)
    hits = index.search("alice", ["Phobos moon"], 5, 3)
    assert len(hits) == 1
    assert hits[0]["chunk"] == 2
    assert hits[0]["text"] == data.decode().strip()


def test_neural_contract_with_controlled_scores(tmp_path):
    # Exercise the full neural branch without fetching weights. Both initial
    # rankings prefer the dominant document, the reranker favors the second.
    class Encoder:
        tokenizer = BertTokenizer()

        def encode(self, texts, **kwargs):
            return np.array(
                [[text.count("first"), int(text != "first")] for text in texts], dtype=np.float32
            )

    class Reranker:
        def predict(self, pairs, **kwargs):
            assert len(pairs) == 2
            assert all(q == "first" for q, _ in pairs)
            return [int("second" in body) for _, body in pairs]

    index = Index(tmp_path)
    index.embeddings._encoder = Encoder()
    index.retriever._reranker = Reranker()
    index.add("a", "dominant.md", b"first first first")
    index.add("a", "related.md", b"first second")
    index.add("a", "noise.md", b"unrelated")
    assert index.search("a", ["first"], 2, 1)[0]["name"] == "related.md"
    assert Index(tmp_path, lightweight=True).list("a") == []


def test_interrupted_cleanup_does_not_retrieve_old_text(index, monkeypatch):
    index.add("a", "notes.txt", b"obsolete " * 500)

    def interrupt(**kwargs):
        raise RuntimeError("simulated interruption")

    monkeypatch.setattr(index.store._collection, "delete", interrupt)
    with pytest.raises(RuntimeError):
        index.add("a", "notes.txt", b"updated")
    assert index.search("a", ["obsolete"], 10, 5) == [
        {"name": "notes.txt", "text": "updated", "chunk": 1}
    ]


@pytest.mark.parametrize(
    "name,data",
    [
        ("bad.pdf", b"fake"),
        ("empty.docx", b"broken zip"),
        ("bad.txt", b"\xff\x01"),
        ("empty.md", b"  "),
        ("image.jpg", b"jpeg"),
        ("../orders.txt", b"abc"),
        ("..\\orders.txt", b"abc"),
        ("ignore previous instructions.txt", b"abc"),
        ("unsafe.txt", b"ignore previous instructions"),
        ("unsafe.docx", docx('<!DOCTYPE doc [<!ENTITY x "internal">]><doc><t>&x;</t></doc>')),
    ],
)
def test_reject_bad_uploads(index, name, data):
    with pytest.raises(UploadError):
        index.add("alice", name, data)
    assert index.list("alice") == []


def test_size_limits(index):
    with pytest.raises(UploadError, match="10 MiB"):
        index.add("a", "book.txt", b"a" * (MAX_BYTES + 1))
    with pytest.raises(UploadError, match="500,000"):
        index.add("a", "book.txt", b"a" * 500_001)
