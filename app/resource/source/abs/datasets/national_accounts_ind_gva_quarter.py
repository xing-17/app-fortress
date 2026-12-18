from __future__ import annotations

from typing import ClassVar

from app.internal.constant.frequencyoption import FrequencyOption
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.abs.dataset import ABSDataset


class NationalAccountsIndGvaQuarterDataset(ABSDataset):
    """
    ABS National Accounts Industry GVA (dataflow ANA_IND_GVA), partitioned by snapshotdate

    Args:
    ----------
        name (str):
            Dataset name, fixed to "national_accounts_ind_gva_quarter"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["snapshotdate"]
        frequency (FrequencyOption):
            Update frequency, fixed to FrequencyOption.QUARTER
        dataflow_id (str):
            ABS dataflow id, fixed to "ANA_IND_GVA"

    """

    name: ClassVar[str] = "national_accounts_ind_gva_quarter"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    frequency: ClassVar[FrequencyOption] = FrequencyOption.QUARTER
    description: ClassVar[str] = (
        "Quarterly estimates of the Production approach of measuring Gross Domestic Product (GDP (P)), "
        "measured in chain volume measures. "
        "Includes estimates of gross value added by industry and subdivision, "
        "and taxes less subsidies on products. "
        "Some series carry UNIT_MEASURE='NA', "
        "so check MEASURE and DATA_ITEM against the ABS table before reading OBS_VALUE as money."
    )
    dataflow_id: ClassVar[str] = "ANA_IND_GVA"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        *ABSDataset.column_annotations,
        ColumnAnnotation(
            name="MEASURE",
            description=(
                "Type of the figure: VCH chain volume measures, C current prices, FCH chain price indexes, DCH implicit price deflators, "
                "ICH index, TCH and TC contributions to growth (chain volume and current prices), R ratio. "
                "PCT_VCH, PCT_C, PCT_FCH, PCT_DCH and PCT_ICH are the percentage changes of the same figures, "
                "PCT_RCH, RC and PCT_RC are revisions."
            ),
        ),
        ColumnAnnotation(
            name="DATA_ITEM",
            description=(
                "Production component of GDP, e.g. GPM Gross domestic product, GPMP Gross domestic product - Production based, "
                "IND_GVA Industry gross value added, VA_BP Gross agricultural value added at basic prices, "
                "and gross value added of sub-industries coded GPM_ such as GPM_FIN Finance and GPM_TEL Telecommunications services."
            ),
        ),
        ColumnAnnotation(
            name="SECTOR",
            description=(
                "Institutional sector: SSS all sectors, PSS private, GSS public, PHS households, GGS general government, "
                "PTS private non-financial corporations, GTS public non-financial corporations, NFS non-financial corporations, "
                "SFS financial corporations, TCS total corporations, SOS non-residents, MSS market sector."
            ),
        ),
        ColumnAnnotation(
            name="TSEST",
            description="Adjustment type of the series: 10 Original, 20 Seasonally Adjusted, 30 Trend, 40 Sensitivity Upper, 50 Sensitivity Lower.",
        ),
        ColumnAnnotation(
            name="INDUSTRY",
            description=(
                "Industry: TOTAL Total All Industries, 97 Farm, 98 Non-farm, or an ANZSIC division letter, "
                "e.g. A Agriculture, Forestry and Fishing, B Mining, C Manufacturing, E Construction, K Financial and Insurance Services."
            ),
        ),
        ColumnAnnotation(
            name="REGION",
            description=(
                "State or territory: AUS Australia, 1 New South Wales, 2 Victoria, 3 Queensland, 4 South Australia, "
                "5 Western Australia, 6 Tasmania, 7 Northern Territory, 8 Australian Capital Territory, 9 Other Territories."
            ),
        ),
        ColumnAnnotation(
            name="FREQ",
            description="Frequency of the series: A annual, Q quarterly, M monthly.",
        ),
        ColumnAnnotation(
            name="UNIT_MULT",
            description="Power-of-ten multiplier of OBS_VALUE, the figure in UNIT_MEASURE is OBS_VALUE x 10^UNIT_MULT, e.g. 0 units, 3 thousands, 6 millions.",
        ),
    ]
