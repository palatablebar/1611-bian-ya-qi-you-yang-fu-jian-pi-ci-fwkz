from .bottle_custody.contracts import Field

EXPOSURE_UNIT = '待复检气体与微水加权偏差（ppm）'
TITLE = '变压器油样复检批次'
ROLE = '电力检修试验员'
OBJECT = '油样单'
TARGET = '实验室复检确认'
ALGORITHM = '截尾协方差与马氏距离'
MODE = 'anomaly'
IS_SURVIVAL = False
MODEL_EPOCH = 'oilguard-1.1'
REGIONS = ('江北站', '园西站', '东沿线')
SIGNAL_NAMES = ('load_adjusted_hydrogen', 'hot_ethylene', 'water_temperature', 'methane_fraction', 'cross_gas_intensity')
RAW_EXPLAIN_INDEX = (0, 2, 5, 1, None)
RESOURCE = '实验室复检半小时'
DEFAULT_BUDGET = 11
ACTION = '送同瓶复检'
MANUAL_ACTION = '复核封签'
NORMAL_ACTION = '留档观察'
WORKFLOW = '优先保留同一采样瓶的复核链，过期和封签冲突转人工。'
PLACEMENT_MODE = 'station_fair'
POOL_LIMIT = 2
SEPARATE_CONTEXTS = False
HAS_WORKBENCH = False
SAMPLE_NAME = 'oilguard_register.csv'

FIELDS = (
    Field('hydrogen', '氢气', 'ppm', 20, 195, False),
    Field('methane', '甲烷', 'ppm', 12, 95, False),
    Field('ethylene', '乙烯', 'ppm', 6, 70, False),
    Field('load', '采样时负荷', '%', 28, 98, False),
    Field('oil_temp', '顶层油温', '℃', 32, 88, False),
    Field('water', '微水', 'ppm', 7, 31, False),
)
