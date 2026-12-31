"""Validated project settings and legacy image mapping."""

from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, Field, model_validator

from .gaps import CATEGORIES, FALLBACK

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")]
Category = Literal[*CATEGORIES]
Rating = Annotated[int, Field(ge=0, le=5)]
Weight = Annotated[int, Field(ge=0, le=100)]
Minutes = Annotated[float, Field(ge=0, le=14400, allow_inf_nan=False)]
Price = Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]
Stage = Literal["prepare", "investigate", "review", "retry"]
STAGES: tuple[Stage, ...] = get_args(Stage)
# Failure impact, field exposure, release relevance and defect history. A starting point to correct per project.
RATINGS: dict[str, tuple[int, int, int, int]] = {
    "BACKGROUND_IDLE": (3, 4, 3, 2),
    "INIT_BOOT": (4, 4, 3, 2),
    "CONFIG_DISABLED": (1, 1, 1, 1),
    "EMULATOR_ONLY": (1, 0, 1, 0),
    "DEAD_CODE": (1, 0, 1, 1),
    "FAULT_INJECTION": (5, 3, 4, 4),
    "LOAD_PERFORMANCE": (4, 4, 4, 3),
    "TEST_HARNESS_ONLY": (1, 0, 1, 0),
    "DEBUG": (1, 1, 1, 0),
    "UNATTRIBUTABLE": (2, 2, 2, 1),
    "UNIT_TEST_COVERED": (1, 2, 2, 1),
    "TRACE_QUALITY": (3, 3, 3, 1),
    "GENUINE_TEST_GAP": (4, 5, 5, 3),
}
LEGACY_IMAGES = {"H0": "H", "H1": "H", "F": "F", "M": "M"}


class CoreSettings(BaseModel):
    cmm: str = ""
    launch: str = ""
    port: int = Field(20000, ge=1, le=65535)


class Area(BaseModel):
    """How much a file or folder matters. Before triage, nothing else is known about a gap."""

    place: str = Field(min_length=1, max_length=200)
    level: Literal["high", "low"]


class TriageSettings(BaseModel):
    model: str = ""
    minutes: int = Field(10, ge=1, le=240)
    automatic: bool = False
    limit: int = Field(10, ge=1, le=200)
    parallel: int = Field(3, ge=1, le=8)  # Sessions at the same time, one gap each.
    areas: list[Area] = Field(default_factory=list, max_length=100)  # The first one that fits counts.
    # What is not worth explaining. A person can still choose it.
    skip: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=100)
    smallest: int = Field(1, ge=1, le=100)
    allowed: list[Category] = Field(default_factory=lambda: list(CATEGORIES))
    weights: tuple[Weight, Weight, Weight, Weight] = (40, 25, 20, 15)
    ratings: dict[Category, tuple[Rating, Rating, Rating, Rating]] = Field(
        default_factory=lambda: dict(RATINGS)
    )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        if sum(self.weights) != 100:
            raise ValueError("Weights must total 100")
        if set(self.ratings) != set(CATEGORIES):
            raise ValueError("Rate every category")
        if FALLBACK not in self.allowed or len(set(self.allowed)) != len(self.allowed):
            raise ValueError("Include Genuine test gap and select each category once")
        return self

    def importance(self, category: str) -> int:
        return (sum(w * r for w, r in zip(self.weights, self.ratings[category], strict=True)) + 2) // 5


class SummarySettings(BaseModel):
    """The model only words the summary. It uses the model of the triage agent."""

    enabled: bool = True
    minutes: int = Field(5, ge=1, le=60)


class TestSettings(BaseModel):
    """macro: what registers a test in the tester source. minutes: for one proposal.
    tries: proposals for the same lines, by the loop and by a person together."""

    __test__ = False  # Not a class of tests, whatever pytest thinks.

    macro: str = Field("", pattern=r"^([A-Za-z_]\w*)?$")
    minutes: int = Field(20, ge=1, le=240)
    tries: int = Field(3, ge=1, le=10)


class StageMinutes(BaseModel):
    manual: Minutes | None = None
    assisted: Minutes | None = None


class Baseline(BaseModel):
    """Active minutes per reviewed gap. With stages, the totals are their sums."""

    manual: Minutes | None = None
    assisted: Minutes | None = None
    stages: dict[Stage, StageMinutes] = Field(default_factory=dict)

    @model_validator(mode="after")
    def add_up_stages(self) -> Self:
        given = [m for stage in self.stages.values() for m in (stage.manual, stage.assisted)]
        if any(minutes is not None for minutes in given):
            self.manual, self.assisted = self._total("manual"), self._total("assisted")
        return self

    def _total(self, side: Literal["manual", "assisted"]) -> float | None:
        """Unknown while a stage is missing, because an empty stage is not a stage that took no time."""
        values = [getattr(self.stages.get(stage), side, None) for stage in STAGES]
        return None if None in values else sum(values)


class Rates(BaseModel):
    """Price of one million tokens. A missing price leaves every cost unavailable."""

    currency: str = Field("USD", pattern=r"^[A-Z]{3}$")
    input: Price | None = None
    cached: Price | None = None
    output: Price | None = None


class Settings(BaseModel):
    export_format: Literal["xml", "json"] = "xml"
    cores: dict[Identifier, CoreSettings] = Field(
        default_factory=lambda: {c: CoreSettings() for c in LEGACY_IMAGES}
    )
    images: dict[Identifier, Identifier] = Field(default_factory=dict)
    descriptions: dict[Identifier, str] = Field(default_factory=dict)
    timeout_minutes: int = Field(180, ge=0)
    artifact_folder: str = ""
    keep_trace: bool = True
    check_fifo: bool = True
    triage: TriageSettings = Field(default_factory=TriageSettings)
    summary: SummarySettings = Field(default_factory=SummarySettings)
    tests: TestSettings = Field(default_factory=TestSettings)
    baseline: Baseline = Field(default_factory=Baseline)
    rates: Rates = Field(default_factory=Rates)

    @model_validator(mode="after")
    def resolve_images(self) -> Self:
        self.images = {c: self.images.get(c, LEGACY_IMAGES.get(c, c)) for c in self.cores}
        self.descriptions = {c: self.descriptions.get(c, "") for c in self.cores}
        for image, members in self.groups().items():
            if image in self.cores and members != (image,):
                raise ValueError("Use a separate image key for shared images")
        return self

    def groups(self) -> dict[str, tuple[str, ...]]:
        grouped: dict[str, list[str]] = {}
        for core, image in self.images.items():
            grouped.setdefault(image, []).append(core)
        return {image: tuple(members) for image, members in grouped.items()}

    def views(self) -> dict[str, tuple[str, ...]]:
        return {c: (c,) for c in self.cores} | {
            i: group for i, group in self.groups().items() if len(group) > 1
        }

    def image(self, view: str) -> str:
        if view not in self.views():
            raise ValueError("Choose a core or shared image from this project")
        return self.images.get(view, view)
