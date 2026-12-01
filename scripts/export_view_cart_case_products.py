"""Export the three frozen product-page lists for the items in the two August replays."""
import argparse
import json

from scripts.basket_demo_model import BasketDemoModel
from scripts.c1_demo_model import C1DemoModel
from scripts.evaluate_cart_recommendations import ROOT, TOP_K
from scripts.export_view_cart_journey import OUTPUT as JOURNEY, case_aliases, export as replay


OUTPUT = ROOT / "docs/recommendation-demo/view-cart-products.json"


def product_cards(prefix, seed, targets, annotated, browse, basket):
    aliases = case_aliases(prefix, seed, targets, annotated)
    cards = {}
    for item, name in list(aliases.items()):
        rankings = {}
        match = browse.search(item, limit=1)
        for mode in ("browse", "cart", "purchase"):
            if mode == "browse":
                rows = browse.recommend(item)["recommendations"] if match and match[0]["item_id"] == item else []
            else:
                rows = basket.recommend(mode, item)["recommendations"]
            if rows and (len(rows) != TOP_K or len({row["item_id"] for row in rows}) != TOP_K):
                raise ValueError("Expected ten distinct frozen product recommendations")
            public = []
            for row in rows:
                target = row["item_id"]
                if target not in aliases:
                    aliases[target] = f"{prefix}{len(aliases) + 1:02d}"
                source = "popular" if row["source"] == "popularity" else row["source"]
                public.append([aliases[target], source])
            rankings[mode] = public
        cards[name] = {"item": name, "rankings": rankings}
    return cards


def export():
    browse = C1DemoModel.load(ROOT)
    basket = BasketDemoModel.load(ROOT)
    cards = {}

    def collect(*case):
        cards.update(product_cards(*case, browse, basket))

    if replay(on_case=collect) != json.loads(JOURNEY.read_bytes()):
        raise ValueError("Source examples no longer match the public August replays")
    return cards


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    cards = export()
    if args.check:
        if cards != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Published case product cards differ from the training rankings")
    else:
        OUTPUT.write_text(json.dumps(cards, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(cards)} case-local product cards across both August examples")


if __name__ == "__main__":
    main()
