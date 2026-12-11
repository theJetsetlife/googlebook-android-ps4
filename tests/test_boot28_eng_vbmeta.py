
import argparse
import copy
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


BUILDER = Path(__file__).resolve().parents[1] / (
    "scripts/build-boot28-dev-vbmeta.py"
)

builder = runpy.run_path(str(BUILDER))

CHANGED_TYPES = builder["CHANGED_TYPES"]
RETAINED_PARTITIONS = builder["RETAINED_PARTITIONS"]

descriptor_inventory = builder["descriptor_inventory"]
validate_original_inventory = builder[
    "validate_original_inventory"
]
expected_final_inventory = builder[
    "expected_final_inventory"
]


class Descriptor:

    def __init__(self, name, payload=b"original"):
        self.partition_name = name
        self.payload = payload

    def encode(self):
        return self.payload


class HashDescriptor(Descriptor):
    pass


class HashtreeDescriptor(Descriptor):
    pass


class ChainDescriptor(Descriptor):
    pass


class PropertyDescriptor:
    pass


MODULE = SimpleNamespace(
    AvbHashDescriptor=HashDescriptor,
    AvbHashtreeDescriptor=HashtreeDescriptor,
    AvbChainPartitionDescriptor=ChainDescriptor,
)


class VbmetaDescriptorTests(unittest.TestCase):

    def setUp(self):
        self.descriptors = []

        for name, kind in CHANGED_TYPES.items():
            cls = (
                HashDescriptor
                if kind == "hash"
                else HashtreeDescriptor
            )

            self.descriptors.append(
                cls(name, name.encode())
            )

        for name in sorted(RETAINED_PARTITIONS):
            cls = (
                HashtreeDescriptor
                if name.endswith("_dlkm")
                else HashDescriptor
            )

            self.descriptors.append(
                cls(name, name.encode())
            )

        self.inventory = descriptor_inventory(
            MODULE,
            self.descriptors,
        )

        self.images = {
            name: Path(name + ".img")
            for name in CHANGED_TYPES
        }

        self.footers = {}

        for name, kind in CHANGED_TYPES.items():
            self.footers[name] = {
                name: {
                    "kind": kind,
                    "encoded": b"rebuilt-" + name.encode(),
                }
            }

    def read_footer(self, module, path):
        return None, [], self.footers[path.stem]

    def expected(self):
        with patch.dict(
            expected_final_inventory.__globals__,
            {
                "read_descriptor_inventory": self.read_footer,
            },
        ):
            return expected_final_inventory(
                MODULE,
                self.inventory,
                self.images,
            )

    def test_original_inventory(self):
        validate_original_inventory(self.inventory)
        self.assertEqual(len(self.inventory), 10)

    def test_duplicate_descriptor_rejected(self):
        with self.assertRaises(ValueError):
            descriptor_inventory(
                MODULE,
                self.descriptors + [HashDescriptor("init_boot")],
            )

    def test_duplicate_across_descriptor_types(self):
        with self.assertRaises(ValueError):
            descriptor_inventory(
                MODULE,
                self.descriptors + [HashDescriptor("system")],
            )

    def test_empty_partition_name_rejected(self):
        with self.assertRaises(ValueError):
            descriptor_inventory(
                MODULE,
                self.descriptors + [HashDescriptor("")],
            )

    def test_chained_partition_rejected(self):
        with self.assertRaises(ValueError):
            descriptor_inventory(
                MODULE,
                self.descriptors + [ChainDescriptor("vbmeta_system")],
            )

    def test_nonpartition_descriptor_not_counted(self):
        result = descriptor_inventory(
            MODULE,
            self.descriptors + [PropertyDescriptor()],
        )

        self.assertEqual(result, self.inventory)

    def test_missing_system_ext_rejected(self):
        del self.inventory["system_ext"]

        with self.assertRaises(ValueError):
            validate_original_inventory(self.inventory)

    def test_unexpected_partition_rejected(self):
        self.inventory["unexpected"] = {
            "kind": "hash",
            "encoded": b"unexpected",
        }

        with self.assertRaises(ValueError):
            validate_original_inventory(self.inventory)

    def test_wrong_init_boot_type_rejected(self):
        self.inventory["init_boot"]["kind"] = "hashtree"

        with self.assertRaises(ValueError):
            validate_original_inventory(self.inventory)

    def test_all_changed_partitions_replaced(self):
        result = self.expected()

        self.assertEqual(len(result), 10)

        for name in CHANGED_TYPES:
            self.assertEqual(
                result[name],
                self.footers[name][name],
            )

    def test_retained_descriptors_unchanged(self):
        result = self.expected()

        for name in RETAINED_PARTITIONS:
            self.assertEqual(
                result[name],
                self.inventory[name],
            )

    def test_missing_changed_image_rejected(self):
        del self.images["system_ext"]

        with self.assertRaises(ValueError):
            self.expected()

    def test_extra_changed_image_rejected(self):
        self.images["boot"] = Path("boot.img")

        with self.assertRaises(ValueError):
            self.expected()

    def test_wrong_footer_partition_rejected(self):
        self.footers["system_ext"] = {
            "system": {
                "kind": "hashtree",
                "encoded": b"wrong",
            }
        }

        with self.assertRaises(ValueError):
            self.expected()

    def test_wrong_footer_type_rejected(self):
        self.footers["init_boot"]["init_boot"]["kind"] = (
            "hashtree"
        )

        with self.assertRaises(ValueError):
            self.expected()

    def test_additional_footer_descriptor_rejected(self):
        self.footers["system_ext"]["vendor"] = {
            "kind": "hashtree",
            "encoded": b"extra",
        }

        with self.assertRaises(ValueError):
            self.expected()


if __name__ == "__main__":
    unittest.main()
