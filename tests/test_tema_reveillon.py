import unittest
from datetime import datetime, timedelta, timezone

from app.tema_reveillon import INICIO, FIM, tema_reveillon_ativo


class TemaReveillonTest(unittest.TestCase):
    def test_limites(self):
        self.assertFalse(tema_reveillon_ativo(INICIO - timedelta(microseconds=1)))
        self.assertTrue(tema_reveillon_ativo(INICIO))
        self.assertTrue(tema_reveillon_ativo(FIM - timedelta(microseconds=1)))
        self.assertFalse(tema_reveillon_ativo(FIM))

    def test_fuso_brasilia(self):
        brasilia = timezone(timedelta(hours=-3))
        self.assertTrue(tema_reveillon_ativo(datetime(2026, 12, 27, 0, 0, tzinfo=brasilia)))
        self.assertFalse(tema_reveillon_ativo(datetime(2027, 1, 9, 0, 0, tzinfo=brasilia)))

    def test_data_sem_fuso(self):
        with self.assertRaises(ValueError):
            tema_reveillon_ativo(datetime(2026, 12, 28))


if __name__ == "__main__":
    unittest.main()
