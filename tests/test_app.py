import contextlib
import http.client
import io
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from lab3_server import Handler, ENDPOINT
from time_words import InputError, time_to_words


class ConversionTests(unittest.TestCase):
    def test_examples(self):
        cases = {
            '12.01.20': 'двенадцать часов одна минута двадцать секунд',
            '00.00.00': 'ноль часов ноль минут ноль секунд',
            '01.02.03': 'один час две минуты три секунды',
            '02.04.05': 'два часа четыре минуты пять секунд',
            '11.12.14': 'одиннадцать часов двенадцать минут четырнадцать секунд',
            '21.21.21': 'двадцать один час двадцать одна минута двадцать одна секунда',
            '22.22.22': 'двадцать два часа двадцать две минуты двадцать две секунды',
            '23.59.59': 'двадцать три часа пятьдесят девять минут пятьдесят девять секунд',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(time_to_words(value), expected)

    def test_invalid(self):
        for value in ['', '1.02.03', '12:01:20', ' 12.01.20', '12.01.20 ',
                      '12.01.20\n', 'ab.cd.ef', '１２.０１.２０', '24.00.00',
                      '12.60.00', '12.00.60', '99.99.99', None, 120120, True]:
            with self.subTest(value=value), self.assertRaises(InputError):
                time_to_words(value)

    def test_all_valid_times(self):
        for h in range(24):
            for m in range(60):
                for s in range(60):
                    result = time_to_words(f'{h:02}.{m:02}.{s:02}')
                    self.assertTrue(result)
                    self.assertFalse(any(c.isdigit() for c in result))
                    self.assertNotIn('  ', result)


class QuietHandler(Handler):
    def log_message(self, *args):
        pass


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, body='', method='POST', path=ENDPOINT, content_type='application/json'):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            connection.request(method, path, body.encode('utf-8'),
                               {'Content-Type': content_type})
            response = connection.getresponse()
            return response.status, json.loads(response.read().decode('utf-8'))
        finally:
            connection.close()

    def test_round_trip_and_server_output(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status, data = self.request('{"time":"12.01.20"}')
        self.assertEqual(status, 200)
        expected = 'двенадцать часов одна минута двадцать секунд'
        self.assertEqual(data, {'time': '12.01.20', 'result': expected})
        self.assertIn('12.01.20 -> ' + expected, output.getvalue())

    def test_bad_requests(self):
        cases = [('{}', 400, 'MISSING_TIME'), ('[]', 400, 'MISSING_TIME'),
                 ('{', 400, 'INVALID_JSON'), ('{"time":123}', 400, 'INVALID_TYPE'),
                 ('{"time":"12:01:20"}', 400, 'INVALID_FORMAT'),
                 ('{"time":"24.00.00"}', 400, 'OUT_OF_RANGE'),
                 ('x' * 4097, 413, 'BODY_TOO_LARGE')]
        for body, expected_status, code in cases:
            with self.subTest(code=code):
                status, data = self.request(body)
                self.assertEqual(status, expected_status)
                self.assertEqual(data['error']['code'], code)
        self.assertEqual(self.request('{}', content_type='text/plain')[0], 415)
        self.assertEqual(self.request(method='GET')[0], 405)
        self.assertEqual(self.request(path='/unknown')[0], 404)


if __name__ == '__main__':
    unittest.main()
