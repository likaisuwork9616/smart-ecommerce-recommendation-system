from hashlib import sha256
import unittest

from scripts.evaluate_cart_recommendations import digest_row
from scripts.verify_purchase_category_to_item import interval, train


class IndependentCategoryItemTests(unittest.TestCase):
    def test_directional_votes_are_unique_by_person_then_break_ties_by_baskets_and_product_id(self):
        categories = {'1':'9', '2':'9', '3':'10', '4':'10', '5':'11', '6':None, '8':'10'}
        orders = [('1','1',0,['1','2','3','4','5','6','8']), ('1','2',10,['1','3']),
                  ('2','4',20,['1','3','4','5','8']), ('3','6',30,['2','5']), ('4','5',40,['8'])]
        _, _, _, directions, _ = train(orders, categories.get)
        self.assertEqual(directions['9'], ['5','3','8','4'])
        self.assertNotIn('6', directions['9'])
        self.assertNotIn('2', directions['9'])

    def test_one_person_buying_repeatedly_does_not_create_a_two_person_direction(self):
        _, _, _, directions, signature = train([('1','1',0,['2','3']), ('1','2',4,['2','3'])],
                                                {'2':'9','3':'10'}.get)
        self.assertFalse(directions)
        self.assertEqual(signature, sha256().hexdigest())

    def test_fit_fingerprint_uses_numeric_category_then_target_id_order(self):
        categories = {'2':'12','3':'8'}
        orders = [('1','1',0,['2','3']),('2','1',3,['2','3'])]
        _, _, _, _, actual = train(orders,categories.get)
        expected = sha256()
        for row in [['8','2',2,2],['12','3',2,2]]:
            digest_row(expected,row)
        self.assertEqual(actual,expected.hexdigest())
        self.assertIsNone(interval({}))


if __name__ == '__main__':
    unittest.main()
