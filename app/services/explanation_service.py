from app.models.schemas import EventExplanation, MovementEvent, RankedNewsArticle

LIKELY_CATALYST_KEYWORDS = (
    "earnings",
    "guidance",
    "lawsuit",
    "regulation",
    "tariff",
    "fed",
    "rate",
    "inflation",
    "launch",
    "upgrade",
    "downgrade",
)


class ExplanationService:
    def build_event_explanation(
        self,
        *,
        movement: MovementEvent,
        related_articles: list[RankedNewsArticle],
        company_name: str | None,
    ) -> EventExplanation:
        confidence = self._determine_confidence(related_articles)
        company_label = company_name or "The company"
        move_phrase = "rose" if movement.direction == "up" else "fell"

        if related_articles:
            top_article = related_articles[0]
            if confidence == "strong":
                summary = (
                    f"{company_label} {move_phrase} {abs(movement.change_pct):.2f}% on {movement.date.isoformat()}. "
                    f"Likely catalyst article: {top_article.title}"
                )
            else:
                summary = (
                    f"{company_label} {move_phrase} {abs(movement.change_pct):.2f}% on {movement.date.isoformat()}. "
                    "The system found contemporaneous related coverage, but the evidence is limited and does not "
                    f"establish a clear causal driver. Top related article: {top_article.title}"
                )
        else:
            summary = (
                f"{company_label} {move_phrase} {abs(movement.change_pct):.2f}% on {movement.date.isoformat()}, "
                "but no strong related news was found in the event window."
            )

        return EventExplanation(summary=summary, confidence=confidence)

    @staticmethod
    def _determine_confidence(related_articles: list[RankedNewsArticle]) -> str:
        if not related_articles:
            return "weak"

        top_article = related_articles[0]
        top_score = top_article.relevance_score
        if top_score >= 7 and ExplanationService.article_looks_like_likely_catalyst(top_article):
            return "strong"
        if top_score >= 4:
            return "medium"
        return "weak"

    @staticmethod
    def article_looks_like_likely_catalyst(article: RankedNewsArticle) -> bool:
        text = f"{article.title} {article.description or ''}".lower()
        return any(keyword in text for keyword in LIKELY_CATALYST_KEYWORDS)
