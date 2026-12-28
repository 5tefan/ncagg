import logging
import os
import tempfile
import unittest
from datetime import datetime

import netCDF4 as nc
import numpy as np

from ncagg import Config
from ncagg.attributes import (
    AttributeHandler,
    StartFirstInputFilename,
    StratAssertConst,
    StratDateCreated,
    StratFirst,
    StratFloatSum,
    StratIntSum,
    StratLast,
    StratStatic,
    StratUniqueList,
    datetime_format,
)
from ncagg.config import DimensionConfig, GlobalAttributeConfig, VariableConfig

test_dir = os.path.dirname(os.path.realpath(__file__))
test_input_file = os.path.join(
    test_dir,
    "data/OR_MAG-L1b-GEOF_G16_s20170431500000_e20170431500599_c20170431501005.nc",
)


class TestAttributeStrategies(unittest.TestCase):
    def setUp(self):
        # having two seconds is on purpose to test the unique list
        self.mock_str_attributes = ["first", "second", "second", "third"]
        self.mock_int_attributes = [1, 2, 2, 3]
        self.mock_float_attributes = [1.1, 2.2, 2.3, 3.3]
        self.test_nc = nc.Dataset(test_input_file)
        self.handler_kwargs = {"config": Config.from_nc(test_input_file)}

    def test_strat_first_gives_first(self):
        process, finalize = StratFirst.setup_handler(**self.handler_kwargs)
        for attr in self.mock_str_attributes:
            process(attr)
        self.assertEqual(finalize(self.test_nc), "first")

    def test_strat_last_gives_last(self):
        process, finalize = StratLast.setup_handler(**self.handler_kwargs)
        for attr in self.mock_str_attributes:
            process(attr)
        self.assertEqual(finalize(self.test_nc), "third")

    def test_strat_unique_list(self):
        process, finalize = StratUniqueList.setup_handler(**self.handler_kwargs)
        for attr in self.mock_str_attributes:
            process(attr)
        self.assertEqual(finalize(self.test_nc), "first, second, third")

    def test_int_sum(self):
        process, finalize = StratIntSum.setup_handler(**self.handler_kwargs)
        for attr in self.mock_int_attributes:
            process(attr)
        self.assertEqual(finalize(self.test_nc), sum(self.mock_int_attributes))

    def test_float_sum(self):
        process, finalize = StratFloatSum.setup_handler(**self.handler_kwargs)
        for attr in self.mock_float_attributes:
            process(attr)
        self.assertAlmostEqual(
            finalize(self.test_nc),
            sum(self.mock_float_attributes),
            places=5,
        )

    def test_assert_const_fails_nonconst(self):
        process, finalize = StratAssertConst.setup_handler(**self.handler_kwargs)
        with self.assertRaises(AssertionError):
            for attr in self.mock_str_attributes:
                process(attr)
        self.assertEqual(finalize(self.test_nc), "first")

    def test_assert_const_pass_consts(self):
        process, finalize = StratAssertConst.setup_handler(**self.handler_kwargs)
        for attr in ["const", "const", "const"]:
            process(attr)
        self.assertEqual(finalize(self.test_nc), "const")

    def test_date_created_close(self):
        process, finalize = StratDateCreated.setup_handler(**self.handler_kwargs)
        for attr in self.mock_str_attributes:
            process(attr)
        # since both of these date time strings may not be created exactly at the same time,
        # only check to make sure they are mostly the same, it's ok if there is some difference
        # in the last milliseconds piece.
        self.assertEqual(
            finalize(self.test_nc)[:-3], datetime_format(datetime.now())[:-3]
        )

    def test_strat_first_filename(self):
        process, finalize = StartFirstInputFilename.setup_handler(**self.handler_kwargs)
        process("test", self.test_nc)
        self.assertIn(".nc", finalize(self.test_nc))

    def test_strat_static(self):
        # set the config for a static "license" attribute...
        value = "Hello world"
        self.handler_kwargs["config"].attrs["license"] = {
            "name": "license",
            "strategy": "static",
            "value": value,
        }
        process, finalize = StratStatic.setup_handler(
            name="license", **self.handler_kwargs
        )
        process("test", self.test_nc)
        self.assertEqual(value, finalize(self.test_nc))

    def test_strat_unique_list_none(self):
        process, finalize = StratUniqueList.setup_handler(**self.handler_kwargs)
        process(None)
        self.assertEqual(finalize(self.test_nc), "")
        process("first, second")
        process(None)
        process("second, third")
        self.assertEqual(finalize(self.test_nc), "first, second, third")

    def test_strat_unique_list_bytes(self):
        process, finalize = StratUniqueList.setup_handler(**self.handler_kwargs)
        process(b"first, second")
        process(np.bytes_(b"second, third"))
        process(bytearray(b"third, fourth"))
        self.assertEqual(finalize(self.test_nc), "first, second, third, fourth")

    def test_strat_unique_list_numeric_scalars(self):
        process, finalize = StratUniqueList.setup_handler(**self.handler_kwargs)
        for attr in [1, np.int32(2), 2, np.float64(3.5)]:
            process(attr)
        self.assertEqual(finalize(self.test_nc), "1, 2, 3.5")

    def test_strat_unique_list_arrays_and_sequences(self):
        process, finalize = StratUniqueList.setup_handler(**self.handler_kwargs)
        process(np.array([1, 2, 2]))
        process(np.array(["2, a", "b"]))
        process(np.array([b"b, c"]))
        process(np.array(4))
        process(np.array([]))
        process(["c", None, "d"])
        self.assertEqual(finalize(self.test_nc), "1, 2, a, b, c, 4, d")

    def test_strat_unique_list_masked_array(self):
        process, finalize = StratUniqueList.setup_handler(**self.handler_kwargs)
        process(np.ma.masked)
        self.assertEqual(finalize(self.test_nc), "")
        process(np.ma.array([1, 2, 3], mask=[False, True, False]))
        self.assertEqual(finalize(self.test_nc), "1, 3")

    def test_int_and_float_sum_skip_none(self):
        int_process, int_finalize = StratIntSum.setup_handler(**self.handler_kwargs)
        for attr in [None, 2, None, 3]:
            int_process(attr)
        self.assertEqual(int_finalize(self.test_nc), 5)

        float_process, float_finalize = StratFloatSum.setup_handler(
            **self.handler_kwargs
        )
        for attr in [None, 1.5, None, 2.25]:
            float_process(attr)
        self.assertAlmostEqual(float_finalize(self.test_nc), 3.75, places=5)

    def test_assert_const_with_ndarray(self):
        process, finalize = StratAssertConst.setup_handler(**self.handler_kwargs)
        process(np.array([1, 2, 3]))
        process(np.array([1, 2, 3]))
        self.assertTrue(np.array_equal(finalize(self.test_nc), np.array([1, 2, 3])))
        with self.assertRaises(AssertionError):
            process(np.array([1, 2, 4]))

    def test_attribute_handler_non_string_and_missing_no_debug_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = os.path.join(tmpdir, "in.nc")
            out_path = os.path.join(tmpdir, "out.nc")
            with nc.Dataset(in_path, "w") as ds:
                ds.setncattr("num_attr", np.int32(7))
                ds.setncattr("arr_attr", np.array([1, 2]))
                ds.setncattr("str_attr", "a, b")
                ds.setncattr("const_arr", np.array([10, 20]))

            cfg = Config(
                DimensionConfig([]),
                VariableConfig([]),
                GlobalAttributeConfig(
                    [
                        {"name": "missing_unique", "strategy": "unique_list"},
                        {"name": "missing_int", "strategy": "int_sum"},
                        {"name": "missing_float", "strategy": "float_sum"},
                        {"name": "num_attr", "strategy": "unique_list"},
                        {"name": "arr_attr", "strategy": "unique_list"},
                        {"name": "str_attr", "strategy": "unique_list"},
                        {"name": "const_arr", "strategy": "constant"},
                    ]
                ),
            )
            handler = AttributeHandler(cfg)

            records = []

            class _ListHandler(logging.Handler):
                def emit(self, record):
                    records.append(record)

            attr_logger = logging.getLogger("ncagg.attributes")
            prev_level = attr_logger.level
            log_handler = _ListHandler(level=logging.DEBUG)
            attr_logger.setLevel(logging.DEBUG)
            attr_logger.addHandler(log_handler)
            try:
                with nc.Dataset(in_path, "r") as ds:
                    handler.process_file(ds)
                    handler.process_file(ds)
            finally:
                attr_logger.removeHandler(log_handler)
                attr_logger.setLevel(prev_level)

            self.assertEqual(records, [])

            with nc.Dataset(out_path, "w") as ds_out:
                handler.finalize_file(ds_out)
                self.assertNotIn("missing_unique", ds_out.ncattrs())
                self.assertEqual(ds_out.getncattr("num_attr"), "7")
                self.assertEqual(ds_out.getncattr("arr_attr"), "1, 2")
                self.assertEqual(ds_out.getncattr("str_attr"), "a, b")
                self.assertTrue(
                    np.array_equal(ds_out.getncattr("const_arr"), np.array([10, 20]))
                )
