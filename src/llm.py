import os
from dotenv import load_dotenv
from src.db import Database
from typing import Optional, List
from pydantic import BaseModel, Field

load_dotenv()


class CompetitorInsights(BaseModel):
    asin: str
    title: Optional[str]
    price: Optional[float]
    currency: Optional[str]
    rating: Optional[float]
    brand: Optional[str]
    reviews: Optional[str]
    key_points: List[str] = Field(default_factory=list)


class AnalysisOutput(BaseModel):
    summary: str
    market_position: str
    main_advantage: str
    main_weakness: str
    strongest_competitor: str
    price_threat_level: str
    top_competitors: List[CompetitorInsights]
    recommendations: List[str]


def format_competitors(db, parent_asin):
    comps = db.search_products({"parent_asin": parent_asin})
    return [
        {
            "asin": c["asin"],
            "title": c["title"],
            "price": c["price"],
            "currency": c.get("currency"),
            "rating": c.get("rating"),
            "brand": c.get("brand", "Unknown"),
            "reviews": c.get("reviews_count", "N/A"),
            "amazon_domain": c.get("amazon_domain")
        }
        for c in comps
    ]

def analyze_competitors(asin):
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_core.prompts import PromptTemplate
    from langchain_core.output_parsers import PydanticOutputParser

    db = Database()
    product = db.get_product(asin)
    competitors = format_competitors(db, asin)

    parser = PydanticOutputParser(pydantic_object=AnalysisOutput)

    template = (
        "You are a market analyst. Given a product and its competitor list, "
        "write a concise analysis. Pay attention to currency and pricing context.\n\n"
        "Product Title: {product_title}\n"
        "Brand: {brand}\n"
        "Price: {currency} {price}\n"
        "Rating: {rating}\n"
        "Categories: {categories}\n"
        "Amazon Domain: {amazon_domain}\n\n"
        "Competitors (JSON): {competitors}\n\n"
        "IMPORTANT: All prices should be displayed with their correct currency symbol. "
        "When comparing prices, ensure you're using the same currency context.\n"
        "CRITICAL INSTRUCTION FOR INSIGHTS: For the fields 'market_position', 'main_advantage', "
        "'main_weakness', 'strongest_competitor', and 'price_threat_level', you MUST write EXACTLY ONE short sentence or phrase! "
        "Do not write paragraphs or multiple sentences for these fields.\n"
        "CRITICAL: When selecting 'top_competitors', you MUST provide EXACTLY 5 genuine competitors. "
        "You MUST ensure a diverse mix of brands! Do not only select competitors from the same brand. "
        "Pick alternative brands that are direct competitors in terms of features, specs, and price point.\n\n"
        "{format_instructions}"
    )

    prompt = PromptTemplate(
        template=template,
        input_variables=["product_title", "brand", "currency", "price", "rating", "categories", "amazon_domain", "competitors"],
        partial_variables={"format_instructions": parser.get_format_instructions()}
    )

    llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0)

    chain = prompt | llm | parser

    amazon_domain = product.get("amazon_domain") if product else "com"

    result = chain.invoke(
        {
            "product_title": product["title"] if product else asin,
            "brand": product.get("brand") if product else None,
            "price": product.get("price") if product else None,
            "currency": product.get("currency") if product else "",
            "rating": product.get("rating") if product else None,
            "categories": product.get("categories") if product else None,
            "amazon_domain": amazon_domain,
            "competitors": competitors,
        }
    )

    lines = [
        "**Summary:**\n" + result.summary + "\n",
        "### Key Insights\n",
        "<small>**Market Position**</small>\n---------------",
        result.market_position + "\n",
        "<small>**Main Advantage**</small>\n---------------",
        result.main_advantage + "\n",
        "<small>**Main Weakness**</small>\n--------------",
        result.main_weakness + "\n",
        "<small>**Strongest Competitor**</small>\n--------------------",
        result.strongest_competitor + "\n",
        "<small>**Price Threat Level**</small>\n------------------",
        result.price_threat_level + "\n",
        "---\n**Top Competitors:**"
    ]
    
    for c in result.top_competitors[:5]:
        pts = "; ".join(c.key_points) if c.key_points else ""
        currency = c.currency if c.currency else ""
        price_str = f"{currency} {c.price}" if currency else f"${c.price}"
        url = f"https://www.amazon.{amazon_domain}/dp/{c.asin}"
        lines.append(f"- **{c.title}** | {price_str} | Rating: {c.rating} | {pts} | [View on Amazon]({url})")

    lines.extend([
        "\n---\n",
        "### Price Comparison Table\n",
        "| Product (Brand & Model) | Price | Rating | Reviews | Link |",
        "|---|---|---|---|---|",
    ])

    for c in result.top_competitors[:5]:
        product_name = c.title.replace("|", "-") if c.title else "Unknown"
        currency = c.currency if c.currency else ""
        price_str = f"{currency} {c.price}" if currency else f"${c.price}"
        rating = c.rating if c.rating else "N/A"
        reviews = c.reviews if c.reviews else "N/A"
        url = f"https://www.amazon.{amazon_domain}/dp/{c.asin}"
        lines.append(f"| {product_name} | {price_str} | {rating} | {reviews} | [Buy Now]({url}) |")

    if result.recommendations:
        lines.append("\n---\n**Recommendations:**")
        for r in result.recommendations:
            lines.append(f"- {r}")

    return "\n".join(lines)
