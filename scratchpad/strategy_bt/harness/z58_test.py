import unittest
import z58_run as z

D = z.date(2021,1,1)


class TestListing(unittest.TestCase):
    def test_future(self):
        ev = {'X':(D,100,110,'stub')}
        p = {s:{D+i*z.DAY:100+i for i in range(5)} for s in ['X','BTCUSDT','ETHUSDT']}
        def entry():
            return z.trades(ev,p,'avoid',1,D,D+4*z.DAY)[0]
        before = entry()
        p['X'][D+2*z.DAY] = 1000
        after = entry()
        self.assertEqual(before[:2],after[:2])
        self.assertNotEqual(before[2],after[2])
        self.assertIsNone(z.order('avoid',D,100,130))
        self.assertEqual(z.order('wait7',D,100,110),D+8*z.DAY)

    def test_fee_mutant(self):
        self.assertAlmostEqual(z.net(1,1),-.00119964)
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(z.net(1,1,fee=0),-.00119964)

    def test_timing_mutant(self):
        t = z.order('long',D,1,1)
        self.assertEqual(t,D+z.DAY)
        with self.assertRaises(AssertionError):
            self.assertEqual(t-z.DAY,D+z.DAY)

    def test_sign_mutant(self):
        r = z.net(100,110)
        self.assertGreater(r,0)
        self.assertLess(z.net(100,110,True),0)
        with self.assertRaises(AssertionError):
            self.assertGreater(-r,0)

    def test_intraday_um(self):
        from unittest.mock import patch
        ev = {"X":(D,1,1,"stub")}
        with patch.object(z,"monthly",return_value=({D+z.DAY:1,D+2*z.DAY:1},{D:(1,1)})):
            self.assertEqual(len(z.trades(ev,{},"short",1,D,D+2*z.DAY)),1)

    def test_sample(self):
        self.assertEqual(z.metrics([('x',D,1,0,0,0,False)]*14,D,D)['p'],1)
        self.assertEqual(z.signp([1,1,1,0]),.125)
        self.assertEqual(z.net(1,None),-1)
        self.assertRaises(ValueError,z.monthly,'X','2023-11')


if __name__=='__main__':
    unittest.main()
