"""Module flags of the product (docs/modules/settings_registry.md). All off until their phase builds them."""

from core.settings_registry.registry import ModuleDef, register_module

register_module(
    ModuleDef("procurement", "Procurement", "ক্রয়"),
    ModuleDef("outbound", "Outbound dispatch", "বহির্গামী প্রেরণ"),
    ModuleDef("custody", "Custody of returnable items", "ফেরতযোগ্য সামগ্রীর জিম্মা"),
    ModuleDef("gate_pass", "Gate pass", "গেট পাস"),
    ModuleDef("condemnation", "Condemnation and disposal", "বাতিল ও নিষ্পত্তি"),
    ModuleDef("rfid", "RFID tracking", "আরএফআইডি ট্র্যাকিং"),
    ModuleDef("ble", "Bluetooth (BLE) tracking", "ব্লুটুথ (বিএলই) ট্র্যাকিং"),
    ModuleDef("ai", "AI insights and assistant", "এআই বিশ্লেষণ ও সহকারী"),
    ModuleDef("sms", "SMS notifications", "এসএমএস বিজ্ঞপ্তি"),
)
