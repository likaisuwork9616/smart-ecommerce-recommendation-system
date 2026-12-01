import unittest

from scripts.export_view_cart_case_products import product_cards


def response(items, source):
    return {"recommendations": [{"item_id": item, "source": source} for item in items]}


class Browse:
    def search(self, item, limit):
        return [{"item_id": item if item != "333" else "3330"}]

    def recommend(self, item):
        return response([item, *(str(n) for n in range(701, 710))], "popularity")


class Basket:
    def recommend(self, mode, item):
        return response([str(n) for n in range(700, 710)], "coadd" if mode == "cart" else "cobuy")


class ViewCartDetailTests(unittest.TestCase):
    def test_shared_case_aliases_preserve_existing_items_and_freeze_modes(self):
        slots = {"browse": [("333", "co_browse")], "cart_fill": [("555", "popular_cart")]}
        cards = product_cards("B", "111", {"555"}, slots, Browse(), Basket())
        self.assertEqual(list(cards), ["B01", "B02", "B03"])
        self.assertEqual(cards["B03"]["rankings"]["browse"], [])
        self.assertEqual(cards["B01"]["rankings"]["browse"][0], ["B01", "popular"])
        cart = cards["B02"]["rankings"]["cart"]
        purchase = cards["B03"]["rankings"]["purchase"]
        self.assertEqual([r[0] for r in cart], [r[0] for r in purchase])
        self.assertEqual(set(r[1] for r in cart), {"coadd"})
        self.assertEqual(set(r[1] for r in purchase), {"cobuy"})
        self.assertTrue(all(r[0].startswith("B") for r in cart))


if __name__ == "__main__":
    unittest.main()
