"""Categorization pipeline. The first decisive step wins and nothing is registered."""

from moneta_classify.model import ModelScore, score_model
from moneta_classify.pipeline_links import index_links
from moneta_classify.pipeline_rows import as_sample
from moneta_classify.pipeline_steps import decide
from moneta_classify.pipeline_types import PipelineInput, PipelineProposal


def classify_batch(data: PipelineInput, *, explain: bool = False) -> tuple[PipelineProposal, ...]:
    """Label a batch. Linkers, then rules, then history, then the model, then the default.

    Returns:
        One proposal per line, in input order. Confirming a line is a later decision.
    """
    index = index_links(data.lines, data.links)
    scores = _scores(data)
    return tuple(
        decide(line, data, index, scores.get(line.link.line_id), explain=explain)
        for line in data.lines
    )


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
