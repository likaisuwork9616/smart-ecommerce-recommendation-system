import unittest

from scripts.evaluate_first_cart_recent_position import reposition


class RecentPositionTests(unittest.TestCase):
    def baseline(self,n):
        return [(str(i),'cobuy' if i<n else 'category') for i in range(9)]+[('recent','recent_view')]

    def test_no_direct_pair_means_first(self):
        old=self.baseline(0)
        self.assertEqual(reposition(old,True),([old[9],*old[:9]],1))

    def test_protect_all_direct_ranks(self):
        for n in (2,9):
            old=self.baseline(n)
            result,position=reposition(old,True)
            self.assertEqual(position,n+1)
            self.assertEqual(result[:n],old[:n])
            self.assertEqual(result[n],old[-1])
            self.assertEqual(result[n+1:],old[n:-1])

    def test_unmodified_or_empty_list(self):
        old=self.baseline(2)
        old[-1]=('10','popular')
        self.assertEqual(reposition(old,False),(old,None))
        self.assertEqual(reposition([],False),([],None))
        with self.assertRaises(ValueError):
            reposition(old,True)

    def test_invalid_noncontiguous_direct_prefix(self):
        old=self.baseline(0)
        old[1]=('1','cobuy')
        with self.assertRaisesRegex(ValueError,'contiguous'):
            reposition(old,True)
