"""A bounded group of disjoint trade cells, with explicit wildcard semantics."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Selection:
    classification: str
    frequency: str
    period: str
    reporters: tuple[int, ...]
    products: tuple[str, ...]
    flows: tuple[str, ...]
    partners: tuple[int, ...] | None = None
    expected_classification: str | None = None
    role: str = "detail"

    def params(self, mode: str, max_records: int) -> dict:
        p = {"period": self.period, "reporterCode": ",".join(map(str, self.reporters)),
             "cmdCode": ",".join(self.products), "flowCode": ",".join(self.flows)}
        if self.partners is not None:
            p["partnerCode"] = ",".join(map(str, self.partners))
        if mode == "authenticated":
            p.update(partner2Code=0, customsCode="C00", motCode=0,
                     maxRecords=max_records, breakdownMode="classic", includeDesc="true")
        return p

    def path(self, mode: str) -> str:
        prefix = "data/v1/get" if mode == "authenticated" else "public/v1/preview"
        return f"/{prefix}/C/{self.frequency}/{self.classification}"

    def matches(self, row: dict) -> bool:
        return (row["typeCode"] == "C" and row["freqCode"] == self.frequency
                and row["period"] == self.period and row["reporterCode"] in self.reporters
                and row["cmdCode"] in self.products and row["flowCode"] in self.flows
                and (self.partners is None or row["partnerCode"] in self.partners)
                and row["partner2Code"] == 0 and row["customsCode"] == "C00"
                and row["motCode"] == 0 and row["mosCode"] == "0"
                and (self.expected_classification is None
                     or row["classificationCode"] == self.expected_classification))
