from django.db import models


class CardStatusChoices(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PUBLISHED = "PUBLISHED", "Published"
    DISCONTINUED = "DISCONTINUED", "Discontinued"


class OfferVariantStatusChoices(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    IN_REVIEW = "IN_REVIEW", "In review"
    PUBLISHED = "PUBLISHED", "Published"
    SUPERSEDED = "SUPERSEDED", "Superseded"
    WITHDRAWN = "WITHDRAWN", "Withdrawn"


class NetworkChoices(models.TextChoices):
    VISA = "VISA", "Visa"
    MASTERCARD = "MASTERCARD", "Mastercard"
    AMEX = "AMEX", "American Express"
    UNIONPAY = "UNIONPAY", "UnionPay"
    JCB = "JCB", "JCB"
    DUAL = "DUAL", "Dual"
    OTHER = "OTHER", "Other"


class CardTierChoices(models.TextChoices):
    CLASSIC = "CLASSIC", "Classic"
    GOLD = "GOLD", "Gold"
    TITANIUM = "TITANIUM", "Titanium"
    PLATINUM = "PLATINUM", "Platinum"
    SIGNATURE = "SIGNATURE", "Signature"
    WORLD = "WORLD", "World"
    INFINITE = "INFINITE", "Infinite"
    OTHER = "OTHER", "Other"


class FeeKindChoices(models.TextChoices):
    ANNUAL = "ANNUAL", "Annual"
    JOINING = "JOINING", "Joining"
    SUPPLEMENTARY = "SUPPLEMENTARY", "Supplementary"
    LATE = "LATE", "Late"
    OVERLIMIT = "OVERLIMIT", "Overlimit"
    FOREIGN_TXN = "FOREIGN_TXN", "Foreign transaction"
    CASH_ADVANCE = "CASH_ADVANCE", "Cash advance"
    REPLACEMENT = "REPLACEMENT", "Replacement"
    STATEMENT = "STATEMENT", "Statement"
    SMS = "SMS", "SMS"
    OTHER = "OTHER", "Other"


class FeeFrequencyChoices(models.TextChoices):
    ONE_TIME = "ONE_TIME", "One time"
    PER_YEAR = "PER_YEAR", "Per year"
    PER_MONTH = "PER_MONTH", "Per month"
    PER_TXN = "PER_TXN", "Per transaction"
    VARIABLE = "VARIABLE", "Variable"


class InterestRateKindChoices(models.TextChoices):
    PURCHASE = "PURCHASE", "Purchase"
    CASH_ADVANCE = "CASH_ADVANCE", "Cash advance"
    FOREIGN = "FOREIGN", "Foreign"
    BALANCE_TRANSFER = "BALANCE_TRANSFER", "Balance transfer"
    INSTALLMENT = "INSTALLMENT", "Installment"


class RewardSchemeKindChoices(models.TextChoices):
    CASHBACK = "CASHBACK", "Cashback"
    POINTS = "POINTS", "Points"
    MILES = "MILES", "Miles"
    HYBRID = "HYBRID", "Hybrid"


class BenefitKindChoices(models.TextChoices):
    LOUNGE = "LOUNGE", "Lounge"
    BUY1GET1 = "BUY1GET1", "Buy 1 Get 1"
    INSURANCE = "INSURANCE", "Insurance"
    CONCIERGE = "CONCIERGE", "Concierge"
    DISCOUNT = "DISCOUNT", "Discount"
    FUEL = "FUEL", "Fuel"
    GOLF = "GOLF", "Golf"
    INSTALLMENT = "INSTALLMENT", "Installment"
    OTHER = "OTHER", "Other"


class ApplicantTypeChoices(models.TextChoices):
    SALARIED = "SALARIED", "Salaried"
    SELF_EMPLOYED = "SELF_EMPLOYED", "Self employed"
    BUSINESS_OWNER = "BUSINESS_OWNER", "Business owner"
    STUDENT = "STUDENT", "Student"
    OTHER = "OTHER", "Other"


class BankDataSourceKindChoices(models.TextChoices):
    SCHEDULE_OF_CHARGES = "SCHEDULE_OF_CHARGES", "Schedule of charges"
    PRODUCT_PAGE = "PRODUCT_PAGE", "Product page"
    TARIFF_NOTICE = "TARIFF_NOTICE", "Tariff notice"
    PROMOTION = "PROMOTION", "Promotion"
    FAQ = "FAQ", "FAQ"


class FetchMethodChoices(models.TextChoices):
    HTTPX = "HTTPX", "HTTPX"
    PLAYWRIGHT = "PLAYWRIGHT", "Playwright"
    MANUAL_UPLOAD = "MANUAL_UPLOAD", "Manual upload"


class CrawlTriggerChoices(models.TextChoices):
    MANUAL = "MANUAL", "Manual"
    SCHEDULED = "SCHEDULED", "Scheduled"
    WEBHOOK = "WEBHOOK", "Webhook"
    RETRY = "RETRY", "Retry"


class CrawlRunStatusChoices(models.TextChoices):
    RUNNING = "RUNNING", "Running"
    SUCCEEDED = "SUCCEEDED", "Succeeded"
    FAILED = "FAILED", "Failed"
    PARTIAL = "PARTIAL", "Partial"


class CrawlJobStatusChoices(models.TextChoices):
    QUEUED = "QUEUED", "Queued"
    RUNNING = "RUNNING", "Running"
    SUCCEEDED = "SUCCEEDED", "Succeeded"
    FAILED = "FAILED", "Failed"
    RETRYING = "RETRYING", "Retrying"
    SKIPPED_UNCHANGED = "SKIPPED_UNCHANGED", "Skipped unchanged"


class ExtractionRunStatusChoices(models.TextChoices):
    RUNNING = "RUNNING", "Running"
    SUCCEEDED = "SUCCEEDED", "Succeeded"
    FAILED = "FAILED", "Failed"
    PARTIAL = "PARTIAL", "Partial"


class ExtractedFactStatusChoices(models.TextChoices):
    PENDING = "PENDING", "Pending"
    AUTO_APPROVED = "AUTO_APPROVED", "Auto approved"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    SUPERSEDED = "SUPERSEDED", "Superseded"


class ReviewTaskStatusChoices(models.TextChoices):
    OPEN = "OPEN", "Open"
    IN_REVIEW = "IN_REVIEW", "In review"
    DONE = "DONE", "Done"


class ReviewDecisionChoices(models.TextChoices):
    APPROVE = "APPROVE", "Approve"
    REJECT = "REJECT", "Reject"
    EDIT = "EDIT", "Edit"


class LoungeGeographyChoices(models.TextChoices):
    DOMESTIC = "DOMESTIC", "Domestic"
    INTERNATIONAL = "INTERNATIONAL", "International"
    BOTH = "BOTH", "Both"


class LoungeVisitPeriodChoices(models.TextChoices):
    PER_QUARTER = "PER_QUARTER", "Per quarter"
    PER_YEAR = "PER_YEAR", "Per year"
    LIFETIME = "LIFETIME", "Lifetime"
    OTHER = "OTHER", "Other"


class LoungeActivationTypeChoices(models.TextChoices):
    NONE = "NONE", "None"
    SPEND_THRESHOLD = "SPEND_THRESHOLD", "Spend threshold"
    INVITE_ONLY = "INVITE_ONLY", "Invite only"
    OTHER = "OTHER", "Other"


class CapPeriodChoices(models.TextChoices):
    MONTHLY = "MONTHLY", "Monthly"
    QUARTERLY = "QUARTERLY", "Quarterly"
    YEARLY = "YEARLY", "Yearly"
    NONE = "NONE", "None"


class FieldDataTypeChoices(models.TextChoices):
    STRING = "STRING", "String"
    INTEGER = "INTEGER", "Integer"
    DECIMAL = "DECIMAL", "Decimal"
    BOOLEAN = "BOOLEAN", "Boolean"
    DATE = "DATE", "Date"
    JSON = "JSON", "JSON"
    ENUM = "ENUM", "Enum"
