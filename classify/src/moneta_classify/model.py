"""Two logistic-regression heads kept in memory. Nothing is pickled."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import OneHotEncoder

from moneta_classify.features import FeatureRow, Prepared, Sample, prepare, project

_MILLI = Decimal(1000)


@dataclass(frozen=True, eq=False)
class HeadScore:
    """The leading classes of one head and the confidence of the first."""

    top: tuple[str, ...]
    confidence: Decimal
    ranked: tuple[tuple[str, Decimal], ...] = ()


@dataclass(frozen=True, eq=False)
class ModelScore:
    """Scope and category scores for one line. A score does not register it."""

    scope: HeadScore
    label: HeadScore


@dataclass(frozen=True, eq=False)
class MemoryModel:
    """The fitted transformer and both heads."""

    frame: ColumnTransformer
    scope: LogisticRegression
    label: LogisticRegression
    prepared: Prepared


def train_model(samples: Sequence[Sample]) -> MemoryModel:
    """Fit both heads on confirmed allocations.

    The description vector is character n-grams. The merchant vector is word
    n-grams. The remaining columns are one-hot. Weights are the part's share
    of its line.

    Returns:
        A model that lives only in this process.
    """
    prepared = prepare(samples)
    frame = _frame()
    matrix = frame.fit_transform(_matrix(prepared.rows))
    scope = _head()
    label = _head()
    scope.fit(matrix, list(prepared.scopes), sample_weight=list(prepared.weights))
    label.fit(matrix, list(prepared.labels), sample_weight=list(prepared.weights))
    return MemoryModel(frame, scope, label, prepared)


def score_model(model: MemoryModel, samples: Sequence[Sample]) -> tuple[ModelScore, ...]:
    """Score lines with a model that was already fitted.

    Returns:
        One score per sample. The top tuple holds at most three classes.
    """
    matrix = model.frame.transform(_matrix(project(samples, model.prepared)))
    scopes = _score(model.scope, matrix)
    labels = _score(model.label, matrix)
    return tuple(ModelScore(scope, label) for scope, label in zip(scopes, labels, strict=True))


def _frame() -> ColumnTransformer:
    """Build the column transformer described for the two heads.

    Returns:
        An unfitted transformer.
    """
    description = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=2,
        sublinear_tf=True,
    )
    merchant = TfidfVectorizer(analyzer="word", ngram_range=(1, 2))
    categories = OneHotEncoder(handle_unknown="ignore")
    return ColumnTransformer(
        [
            ("description", description, 0),
            ("merchant", merchant, 1),
            ("categories", categories, [2, 3, 4, 5, 6, 7]),
        ],
    )


def _head() -> LogisticRegression:
    """Return one unfitted head.

    Returns:
        Logistic regression with the saga solver.
    """
    return LogisticRegression(
        solver="saga",
        C=4.0,
        max_iter=3000,
        class_weight="balanced",
        random_state=0,
    )


def _matrix(rows: Sequence[FeatureRow]) -> list[list[str]]:
    """Lay feature rows out as columns the transformer can read.

    Returns:
        One list of eight strings per row.
    """
    return [
        [
            row.text.description,
            row.text.merchant_key,
            row.codes.txn_type,
            row.codes.account_id,
            row.codes.sign,
            row.codes.day_bin,
            row.codes.amount_bin,
            row.codes.amount_token,
        ]
        for row in rows
    ]


def _score(head: LogisticRegression, matrix: object) -> list[HeadScore]:
    """Rank the classes of one head.

    Returns:
        One score per row of `matrix`.
    """
    classes = [str(name) for name in head.classes_]
    raw = head.predict_proba(matrix)
    return [_one(classes, [float(value) for value in row]) for row in raw]


def _one(classes: list[str], probs: list[float]) -> HeadScore:
    """Keep the three most likely classes.

    Returns:
        Those classes and the confidence of the first, to the thousandth.
    """
    order = sorted(range(len(classes)), key=lambda index: (-probs[index], index))
    chosen = tuple(classes[index] for index in order[:3])
    ranked = tuple((classes[index], _thousandths(probs[index])) for index in order[:3])
    return HeadScore(chosen, ranked[0][1], ranked)


def _thousandths(probability: float) -> Decimal:
    """Round a probability to three decimal places.

    Returns:
        A decimal from 0 to 1.
    """
    scaled = (Decimal(str(probability)) * _MILLI).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return Decimal(int(scaled)) / _MILLI
