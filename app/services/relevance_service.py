from datetime import date

from app.models.schemas import MovementEvent, NewsArticle, RankedNewsArticle

COMPANY_SUFFIXES = {
    "inc",
    "inc.",
    "corp",
    "corp.",
    "corporation",
    "co",
    "co.",
    "company",
    "ltd",
    "ltd.",
    "plc",
    "holdings",
    "group",
}


class RelevanceService:
    def rank_articles(
        self,
        *,
        event: MovementEvent,
        articles: list[NewsArticle],
        ticker: str,
        company_name: str | None,
        limit: int = 3,
    ) -> list[RankedNewsArticle]:
        ranked_articles = [
            self._rank_single_article(event=event, article=article, ticker=ticker, company_name=company_name)
            for article in articles
        ]
        ranked_articles.sort(
            key=lambda article: (
                article.relevance_score,
                article.published_at.isoformat() if article.published_at else "",
                article.title.lower(),
            ),
            reverse=True,
        )
        return ranked_articles[:limit]

    def _rank_single_article(
        self,
        *,
        event: MovementEvent,
        article: NewsArticle,
        ticker: str,
        company_name: str | None,
    ) -> RankedNewsArticle:
        score = 0.0
        signals: list[str] = []
        company_terms = self._build_company_terms(ticker=ticker, company_name=company_name)
        title = (article.title or "").lower()
        description = (article.description or "").lower()

        if self._contains_any(title, company_terms):
            score += 4.0
            signals.append("title_mentions_company_or_ticker")

        if self._contains_any(description, company_terms):
            score += 2.0
            signals.append("description_mentions_company_or_ticker")

        if article.published_at:
            day_delta = abs((article.published_at.date() - event.date).days)
            if day_delta == 0:
                score += 2.0
                signals.append("published_same_day")
            elif day_delta == 1:
                score += 1.0
                signals.append("published_within_one_day")

        return RankedNewsArticle(
            **article.model_dump(),
            relevance_score=round(score, 4),
            relevance_signals=signals,
        )

    @staticmethod
    def _contains_any(text: str, terms: set[str]) -> bool:
        return any(term in text for term in terms if term)

    def _build_company_terms(self, *, ticker: str, company_name: str | None) -> set[str]:
        terms = {ticker.lower()}
        if not company_name:
            return terms

        lowered_name = company_name.lower().strip()
        terms.add(lowered_name)

        simplified_words = [
            word
            for word in lowered_name.replace(",", " ").split()
            if word not in COMPANY_SUFFIXES
        ]
        simplified_name = " ".join(simplified_words).strip()
        if simplified_name:
            terms.add(simplified_name)

        return terms
