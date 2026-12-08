from __future__ import annotations
from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, Field


class RuleType(str, Enum):
    PERCENTAGE_OFF = "percentage_off"
    FIXED_OFF = "fixed_off"
    BUY_X_GET_Y = "buy_x_get_y"
    BUNDLE_PRICE = "bundle_price"
    ORDER_THRESHOLD = "order_threshold"
    NTH_VISIT_MONTH = "nth_visit_month"
    ONCE_PER_30_DAYS = "once_per_30_days"


class BundleItemSpec(BaseModel):
    target_type: Literal["item", "category"]
    target_id: str
    qty: int = Field(ge=1)


class RuleDefinition(BaseModel):
    rule_id: str = Field(min_length=1, max_length=100)
    name: str = ""
    rule_type: RuleType
    priority: int = 0
    exclusivity_group: Optional[str] = None
    stackable: bool = False
    active: bool = True

    # percentage_off / fixed_off / optional target for once_per_30_days
    target_type: Optional[Literal["item", "category", "order"]] = None
    target_id: Optional[str] = None
    percent: Optional[int] = Field(default=None, ge=1, le=100)
    amount_minor: Optional[int] = Field(default=None, ge=0)

    # buy_x_get_y
    buy_target_type: Optional[Literal["item", "category"]] = None
    buy_target_id: Optional[str] = None
    buy_qty: Optional[int] = Field(default=None, ge=1)
    get_target_type: Optional[Literal["item", "category"]] = None
    get_target_id: Optional[str] = None
    get_qty: Optional[int] = Field(default=None, ge=1)

    # bundle_price
    bundle_items: Optional[list[BundleItemSpec]] = None
    bundle_price_minor: Optional[int] = Field(default=None, ge=0)

    # order_threshold
    min_spend_minor: Optional[int] = Field(default=None, ge=0)
    discount_type: Optional[Literal["fixed", "percentage"]] = None
    discount_value: Optional[int] = Field(default=None, ge=1)

    # nth_visit_month
    nth_visit: Optional[int] = Field(default=None, ge=1)
    every_nth: bool = False


class CartLineInput(BaseModel):
    line_id: Optional[str] = None
    sku: str = Field(min_length=1)
    category: str = Field(min_length=1)
    qty: int = Field(ge=1)
    unit_price_minor: int = Field(ge=0)


class CustomerContext(BaseModel):
    customer_id: str = Field(min_length=1)
    branch_id: str = "branch-1"
    monthly_visit_count: Optional[int] = None  # 1-based current visit if overridden
    used_30d_rule_ids: list[str] = Field(default_factory=list)


class QuoteRequest(BaseModel):
    customer_id: str = Field(min_length=1)
    branch_id: str = "branch-1"
    lines: list[CartLineInput] = Field(min_length=1)
    customer_context: Optional[CustomerContext] = None


class AppliedRuleTrace(BaseModel):
    rule: str
    units: list[str]
    saving: int


class RejectedRuleTrace(BaseModel):
    rule: str
    reason: str


class PricingTrace(BaseModel):
    applied: list[AppliedRuleTrace]
    rejected: list[RejectedRuleTrace]
    version: int


class LineAllocation(BaseModel):
    line_id: str
    sku: str
    category: str
    qty: int
    unit_price_minor: int
    gross_minor: int
    discount_minor: int
    net_minor: int


class QuoteResponse(BaseModel):
    quote_id: str
    version_id: int
    subtotal_minor: int
    discount_minor: int
    total_minor: int
    line_allocations: list[LineAllocation]
    trace: PricingTrace


class ReplayResponse(BaseModel):
    quote_id: str
    version_id: int
    matches_original: bool
    original_total_minor: int
    replayed_total_minor: int
    original_trace: PricingTrace
    replayed_trace: PricingTrace


class RuleVersionCreate(BaseModel):
    created_by: str = "marketing"
    rules: list[RuleDefinition]


class RuleVersionResponse(BaseModel):
    version_id: int
    status: str
    checksum: str
    created_by: str
    rule_count: int
    rules: list[RuleDefinition]


class OrderReserveRequest(BaseModel):
    quote_id: Optional[str] = None
    customer_id: str
    branch_id: str = "branch-1"
    lines: list[CartLineInput] = Field(min_length=1)


class OrderResponse(BaseModel):
    order_id: str
    quote_id: Optional[str]
    customer_id: str
    branch_id: str
    version_id: int
    status: str
    subtotal_minor: int
    discount_minor: int
    total_minor: int
    line_allocations: list[LineAllocation]
    trace: PricingTrace


class ReturnLineRequest(BaseModel):
    line_id: str
    qty: int = Field(ge=1)


class ReturnResponse(BaseModel):
    order_id: str
    line_id: str
    returned_qty: int
    refund_minor: int
    order_status: str


class SimulationRequest(BaseModel):
    draft_version_id: int
    lookback_days: int = Field(default=7, ge=1, le=90)
    max_quotes: int = Field(default=500, ge=1, le=5000)


class SimulationDiffSample(BaseModel):
    quote_id: str
    old_total_minor: int
    new_total_minor: int
    delta_minor: int


class SimulationResponse(BaseModel):
    draft_version_id: int
    quotes_evaluated: int
    baseline_total_minor: int
    simulated_total_minor: int
    total_delta_minor: int
    affected_quotes: int
    samples: list[SimulationDiffSample]
