"""Categorization pipeline. The first decisive step wins and nothing is registered."""

from moneta_classify.history import index_past
from moneta_classify.model import ModelScore, score_model
from moneta_classify.pipeline_linked import as_parent_parts
from moneta_classify.pipeline_links import index_links
from moneta_classify.pipeline_rows import as_sample
from moneta_classify.pipeline_steps import Prepared, decide
from moneta_classify.pipeline_types import PipelineInput, PipelineProposal


def classify_batch(data: PipelineInput, *, explain: bool = False) -> tuple[PipelineProposal, ...]:
    """Label a batch. Linkers, then rules, then history, then the model, then the default.

    A fee or a refund is labelled after every other line, so that it can copy the proposal of a
    purchase in the same batch.

    Returns:
        One proposal per line, in input order. Confirming a line is a later decision.
    """
    index = index_links(data.lines, data.links)
    batch = Prepared(data, index, index_past(data.past), _scores(data), explain)
    held = data.links.parent_parts
    found = {
        line.link.line_id: decide(line, batch, held)
        for line in data.lines
        if line.link.line_id not in index.parents
    }
    parts = {key: as_parent_parts(item) for key, item in found.items()} | dict(held)
    for line in data.lines:
        if line.link.line_id in index.parents:
            found[line.link.line_id] = decide(line, batch, parts)
    return tuple(found[line.link.line_id] for line in data.lines)


def _scores(data: PipelineInput) -> dict[str, ModelScore]:
    """Score every line when a model was supplied.

    Returns:
        Scores keyed by line id. An absent model scores nothing.
    """
    if data.model is None:
        return {}
    samples = tuple(as_sample(line) for line in data.lines)
    scored = score_model(data.model, samples)
    return {line.link.line_id: score for line, score in zip(data.lines, scored, strict=True)}
