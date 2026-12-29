INSERT INTO device_models (model, model_name, source_file)
VALUES
    ('EDIS-760D', '华为智慧屏 MateTV 2', 'manual_huawei'),
    ('EDIS-770D', '华为智慧屏 MateTV 2', 'manual_huawei'),
    ('EDIS-780D', '华为智慧屏 MateTV 2', 'manual_huawei'),
    ('EDIS-790D', '华为智慧屏 MateTV 2', 'manual_huawei'),
    ('EDIS-770C', '华为智慧屏 MateTV 2 Pro', 'manual_huawei'),
    ('EDIS-780C', '华为智慧屏 MateTV 2 Pro', 'manual_huawei'),
    ('EDIS-790C', '华为智慧屏 MateTV 2 Pro', 'manual_huawei'),
    ('EDIS-710C', '华为智慧屏 MateTV 2 Max', 'manual_huawei'),
    ('EDIS-760E', '华为智慧屏 MateTV 2 悦享版', 'manual_huawei'),
    ('EDIS-770E', '华为智慧屏 MateTV 2 悦享版', 'manual_huawei'),
    ('EDIS-780E', '华为智慧屏 MateTV 2 悦享版', 'manual_huawei'),
    ('NYHS-360A', '华为 Vision 智慧屏 5', 'manual_huawei'),
    ('NYHS-370A', '华为 Vision 智慧屏 5', 'manual_huawei'),
    ('NYHS-380A', '华为 Vision 智慧屏 5', 'manual_huawei'),
    ('NYHS-390A', '华为 Vision 智慧屏 5', 'manual_huawei'),
    ('NYHS-360B', '华为 Vision 智慧屏 5 Pro', 'manual_huawei'),
    ('NYHS-370B', '华为 Vision 智慧屏 5 Pro', 'manual_huawei'),
    ('NYHS-380B', '华为 Vision 智慧屏 5 Pro', 'manual_huawei')
    ('TGRM-W30DM', '华为 MatePad 11.5S 2024', 'manual_huawei')
ON CONFLICT (model, model_name, ver_name, source_file) DO NOTHING;
