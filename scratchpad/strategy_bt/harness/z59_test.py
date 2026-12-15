import unittest
from z59_run import np, daily, signals, weights, compare


def sample():
    t = np.arange(100)
    c = np.column_stack([1.001**t, 1.002**t, 1.003**t])
    return np.stack([c,c,np.ones_like(c)],axis=2)


class Tests(unittest.TestCase):
    def test_prefix(self):
        a = sample()
        b = a.copy()
        b[65:,1:] = np.nan
        for j in range(6):
            np.testing.assert_array_equal(signals(a,14,j)[:66], signals(b,14,j)[:66])

    def test_cost_mutant(self):
        a = sample()[:2]
        w = weights(a)[1]
        self.assertAlmostEqual(np.prod(1+daily(a,w)), 1.001*.9994**2)
        self.assertNotAlmostEqual(np.prod(1+daily(a,w,0)), 1.001*.9994**2)

    def test_same_day_mutant(self):
        a = sample()
        self.assertEqual(signals(a,7,5)[7],0)
        self.assertEqual(signals(a,7,5,lag=0)[7],1)

    def test_reversed_mutant(self):
        a = sample()
        self.assertEqual(signals(a,7,2)[-1],2)
        self.assertEqual(signals(a,7,2,sign=-1)[-1],1)

    def test_delist(self):
        a = sample()
        a[:,:,:2] = 1.
        a[5:,1] = np.nan
        w = weights(a)[2]
        self.assertEqual(daily(a,w,0)[5],-.5)
        self.assertEqual(w[6,1],0)

    def test_listing(self):
        a = sample()
        a[:5,1] = np.nan
        w = weights(a)[2]
        self.assertEqual(w[5,1],0)
        self.assertEqual(w[6,1],.5)

    def test_drift(self):
        a = sample()[:2]
        a[:,:,:2] = 1
        a[1,0,:2] = 2
        w = .6 * weights(a)[1]
        expected = (1-.6*.0006)*1.6*(1-.15*.0006)*(1-.6*.0006)
        self.assertAlmostEqual(np.prod(1+daily(a,w)), expected)

    def test_null(self):
        self.assertEqual(compare(np.zeros(30),np.zeros(30))["p"],1)


if __name__ == "__main__":
    unittest.main()
