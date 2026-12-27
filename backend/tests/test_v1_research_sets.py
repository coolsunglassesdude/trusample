"""Passages from the research context that relate to a dataset version."""

import pytest
from test_v1_datasets import at_once
from test_v1_documents import TIME
from test_v1_mapping import Lab, decided, steps

from app.database.models import DocumentPassage, ResearchPassage, ResearchSet
from app.dataset.research_set import MAX_PASSAGES, find_passages

DATA = b"plot_id,grain_yield_t_ha,soil_ph,date\n1,2,3,2026-01-01\n"
REVIEW = (
    b"Introduction\nGrain yields level off at high nitrogen rates.\n\n"
    b"Results\nIt rained on most days.\n\n"
    b"Discussion\nEvery plot had a soil pH near 6, and the grain yield followed it.\n\n"
)


class Context(Lab):
    def context(self, name="review.txt", content=REVIEW, **data):
        document = self.upload(name, content, category="research_context", **data)
        self.work()
        return document

    def prepare(self, ref, status=200, methodology=None):
        return self.change(ref, "/research-set", {"methodologyId": methodology}, status)

    def versions_of_context(self):
        return {document["version"]: document["status"] for document in self.list()}

    def found(self, ref, **options):
        return self.prepare(ref, **options)["researchSet"]["passages"]


@pytest.fixture
def lab(env):
    return Context(env)


def names(passages):
    return [passage["filename"] for passage in passages]


def test_related_passages_are_found_and_kept(lab):
    document = lab.context()
    ref = lab.dataset(DATA)
    assert lab.of(ref)["researchSet"] is None
    assert steps(lab.of(ref))["research_set"] == (False, "Not prepared yet")

    overview = lab.prepare(ref)
    assert lab.of(ref) == overview
    research_set = overview["researchSet"]
    assert TIME.fullmatch(research_set["preparedAt"])
    best, second = research_set["passages"]
    assert set(best.pop("matchedTerms")) == {"grain yield", "soil ph", "plot"}
    assert best.pop("id") != second["id"]
    assert 0 < second["relevance"] < best.pop("relevance") < 1
    assert best == {
        "documentId": document["id"],
        "filename": "review.txt",
        "documentVersion": 1,
        "category": "research_context",
        "source": "Discussion",
        "text": "Discussion\nEvery plot had a soil pH near 6, and the grain yield followed it.",
    }
    assert second["matchedTerms"] == ["grain yield"]  # although it says "yields"
    assert steps(overview)["research_set"] == (True, "2 passages")
    assert decided(overview) == ["Prepared the Research Set"]


def test_nothing_related_gives_an_empty_set(lab):
    lab.context(content=b"It rained on most days.")
    overview = lab.prepare(lab.dataset(DATA))
    assert overview["researchSet"]["passages"] == []
    assert steps(overview)["research_set"] == (True, "0 passages")


def test_no_methodology_and_no_documents_are_needed(lab):
    assert lab.found(lab.dataset(DATA)) == []


def test_only_research_context_that_applies_is_searched(lab):
    lab.methodology(content=REVIEW)
    elsewhere = lab.experiment("Elsewhere")["id"]
    lab.context("elsewhere.txt", experimentId=elsewhere)
    lab.context("own.txt", experimentId=lab.experiment_id)
    lab.context("project.txt")
    lab.context("table.csv", b"grain yield\n1\n")
    ref = lab.dataset(DATA)
    lab.upload("waiting.txt", REVIEW, category="research_context")
    assert set(names(lab.found(ref))) == {"own.txt", "project.txt"}


def test_only_the_newest_readable_version_is_searched(lab):
    lab.context(content=b"Old: the grain yield was low.")
    lab.context(content=b"New: the grain yield was high.")
    ref = lab.dataset(DATA)
    [passage] = lab.found(ref)
    assert (passage["documentVersion"], passage["text"][:3]) == (2, "New")

    lab.context(content=b"\n \n")  # nothing can be read from it
    assert lab.versions_of_context() == {1: "processed", 2: "processed", 3: "failed"}
    [passage] = lab.found(ref)
    assert passage["documentVersion"] == 2


def test_a_confirmed_variable_is_searched_for_too(lab):
    lab.context(content=b"The grain yield was low.")
    first = lab.methodology("Grain yield", "first.txt")
    second = lab.methodology("Colour", "second.txt")
    ref = lab.dataset(b"GY\n1\n")
    assert lab.found(ref, methodology=first) == []
    lab.set(ref, "GY", "Grain yield", methodology=first)
    [passage] = lab.found(ref, methodology=first)
    assert passage["matchedTerms"] == ["grain yield"]
    assert lab.found(ref, methodology=second) == []


def test_a_suggestion_is_not_searched_for(lab):
    lab.context(content=b"Plant colour varied.")
    lab.methodology("Plant colour index")
    ref = lab.dataset(b"index\n1\n")
    assert lab.of(ref)["mappings"][0]["status"] == "needs_review"
    assert lab.found(ref) == []


def test_preparing_again_replaces_the_set(lab):
    lab.context("first.txt")
    ref = lab.dataset(DATA)
    before = lab.prepare(ref)
    lab.context("second.txt")
    assert lab.of(ref)["researchSet"] == before["researchSet"]  # until asked again
    after = lab.prepare(ref)
    assert set(names(after["researchSet"]["passages"])) == {"first.txt", "second.txt"}
    assert after["researchSet"]["preparedAt"] >= before["researchSet"]["preparedAt"]
    assert decided(after) == ["Prepared the Research Set"] * 2
    assert (lab.count(ResearchSet), lab.count(ResearchPassage)) == (1, 4)


def test_each_version_has_its_own_set(lab):
    lab.context()
    ref = lab.dataset(DATA)
    lab.prepare(ref)
    second = lab.add_version(ref, b"rained\n1\n")
    lab.work()
    assert lab.of(second)["researchSet"] is None
    [passage] = lab.found(second)
    assert passage["matchedTerms"] == ["rained"]
    assert len(lab.of(ref)["researchSet"]["passages"]) == 2


def test_deleting_a_document_removes_its_passages(lab):
    document = lab.context("first.txt")
    lab.context("second.txt")
    ref = lab.dataset(DATA)
    lab.prepare(ref)
    lab.on(document, "DELETE", status=204)
    overview = lab.of(ref)
    assert names(overview["researchSet"]["passages"]) == ["second.txt"] * 2
    assert steps(overview)["research_set"] == (True, "2 passages")


def test_reading_a_document_again_leaves_the_set_alone(lab):
    document = lab.context()
    ref = lab.dataset(DATA)
    before = lab.prepare(ref)["researchSet"]
    lab.on(document, "POST", "/reprocess")
    lab.work()
    assert lab.of(ref)["researchSet"] == before


def test_a_file_must_have_been_read(lab):
    ref = lab.register(content=b"only a header\n")
    message = "This dataset is still being processed."
    assert lab.prepare(ref, 409)["message"] == message
    lab.work()
    assert lab.prepare(ref, 409)["message"].startswith("No table was found.")
    assert lab.count(ResearchSet) == 0


def test_methodology_that_does_not_apply_is_refused(lab):
    draft = lab.processed()["id"]
    error = lab.prepare(lab.dataset(DATA), 422, draft)
    assert error["message"] == "This methodology does not apply to this dataset."


def test_preparing_at_the_same_time_leaves_one_set(lab):
    lab.context()
    ref = lab.dataset(DATA)
    results = at_once(3, lambda: len(lab.found(ref)))
    assert results == [2, 2, 2]
    assert (lab.count(ResearchSet), lab.count(ResearchPassage)) == (1, 2)


# The search itself


def search(names, *texts):
    passages = [DocumentPassage(text=text) for text in texts]
    return [(m.passage.text, m.terms) for m in find_passages(names, passages)]


@pytest.mark.parametrize(
    "name, text, terms",
    [
        ("grain_yield_t_ha", "Grain yield fell.", ["grain yield"]),
        ("grain_yield_t_ha", "The yield of grain fell.", ["grain", "yield"]),
        ("grain_yield_t_ha", "Migraine yielded.", []),
        ("larva_id", "A larva was lost.", ["larva"]),
        ("species", "Two species.", ["species"]),
        ("ph", "The pH was 6.", ["ph"]),
        ("ph", "The phase changed.", []),
        ("Soil pH (0-30 cm)", "Soil pH matters.", ["soil ph"]),
        ("rate_of_growth", "Of all of them.", []),
        ("Größe_mm", "Die Größe war gering.", ["größe"]),
        ("grain_yield", "grain_yield was missing", ["grain yield"]),
        # Too general to say anything about the subject.
        ("sample_id", "The sample ID was lost.", []),
        ("date", "The date was wrong.", []),
        ("n", "n = 5", []),
        ("Column 3", "Column 3 is empty.", []),
        ("___", "___", []),
    ],
)
def test_what_a_passage_is_matched_on(name, text, terms):
    assert [found for _, found in search([name], text)] == ([terms] if terms else [])


def test_rare_terms_count_more():
    common = [f"The yield of field {n}." for n in range(9)]
    texts = [text for text, _ in search(["yield", "nitrate"], *common, "Some nitrate.")]
    assert texts == ["Some nitrate.", *common]  # equal ones stay in order


def test_only_the_best_passages_are_kept():
    found = search(["yield"], *(f"yield {n}" for n in range(MAX_PASSAGES + 5)))
    assert len(found) == MAX_PASSAGES


def test_relevance_stays_between_0_and_1():
    words = [f"term{chr(97 + n)}{chr(97 + m)}" for n in range(20) for m in range(20)]
    passages = [DocumentPassage(text=" ".join(words))] + [
        DocumentPassage(text="nothing") for _ in range(500)
    ]
    [match] = find_passages(words, passages)
    assert 0 < match.relevance <= 1
