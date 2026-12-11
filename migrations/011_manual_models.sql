INSERT INTO device_models (model, model_name, source_file)
VALUES
    ('EDIS-760B', '华为智慧屏 MateTV', 'manual_huawei'),
    ('EDIS-770B', '华为智慧屏 MateTV', 'manual_huawei'),
    ('EDIS-780B', '华为智慧屏 MateTV', 'manual_huawei'),
    ('EDIS-790B', '华为智慧屏 MateTV', 'manual_huawei'),
    ('EDIS-770A', '华为智慧屏 MateTV Pro', 'manual_huawei'),
    ('EDIS-780A', '华为智慧屏 MateTV Pro', 'manual_huawei'),
    ('EDIS-790A', '华为智慧屏 MateTV Pro', 'manual_huawei'),
    ('EDIS-710A', '华为智慧屏 MateTV Max', 'manual_huawei')
ON CONFLICT (model, model_name, ver_name, source_file) DO NOTHING;
