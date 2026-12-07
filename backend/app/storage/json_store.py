import json
from pathlib import Path
from typing import Optional

from app.storage.merge import dedupe_companies, merge_company_lists
from app.storage.models import Company, ScrapedData


class JsonStore:
    def __init__(self, data_dir: str = "data/companies"):
        self.data_dir = Path(data_dir)

    def save_scraped_data(self, data: ScrapedData) -> Path:
        """Dosyayı verilen veriyle aynen yazar. Yeni bir scrape sonucunu
        kaydetmek için bunun yerine `merge_scraped_data` kullanın; aksi halde
        başvuru durumu/notlar silinir."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        file_path = self.data_dir / f"{data.source}.json"
        tmp_path = file_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(data.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        # Yarım kalan bir yazma mevcut dosyayı bozmasın.
        tmp_path.replace(file_path)
        return file_path

    def merge_scraped_data(self, data: ScrapedData) -> ScrapedData:
        """Yeni scrape sonucunu mevcut dosyayla birleştirip kaydeder.

        Başvuru durumu, notlar ve sonradan bulunmuş web sitesi/e-posta
        korunur; bu scrape'te çıkmayan eski şirketler silinmez
        (kurallar: app/storage/merge.py). Birleşmiş veriyi döner."""
        existing = self.load_scraped_data(data.source)
        companies = merge_company_lists(
            existing.companies if existing else [], data.companies
        )
        merged = data.model_copy(
            update={"companies": companies, "total_companies": len(companies)}
        )
        self.save_scraped_data(merged)
        return merged

    def load_scraped_data(self, source: str) -> Optional[ScrapedData]:
        file_path = self.data_dir / f"{source}.json"
        if not file_path.exists():
            return None
        raw = json.loads(file_path.read_text(encoding="utf-8"))
        return ScrapedData(**raw)

    def list_sources(self) -> list[str]:
        if not self.data_dir.exists():
            return []
        return [p.stem for p in self.data_dir.glob("*.json")]

    def get_all_companies(self) -> list[Company]:
        companies: list[Company] = []
        for source in self.list_sources():
            data = self.load_scraped_data(source)
            if data:
                companies.extend(dedupe_companies(data.companies))
        return companies

    def update_company(self, source: str, company_id: str, updates: dict) -> bool:
        data = self.load_scraped_data(source)
        if not data:
            return False

        # Eski dosyalarda aynı id birden fazla kez geçebiliyor; hepsini
        # güncelle ki kopyalar birbirinden ve DB'den kopmasın.
        found = False
        for i, company in enumerate(data.companies):
            if company.id == company_id:
                # Modeli yeniden kur: "applied" gibi düz string'ler enum'a
                # dönüşsün ve geçersiz değerler dosyaya yazılmadan hata versin.
                data.companies[i] = Company(**{**company.model_dump(), **updates})
                found = True

        if found:
            self.save_scraped_data(data)
        return found

    def delete_company(self, source: str, company_id: str) -> bool:
        data = self.load_scraped_data(source)
        if not data:
            return False

        original_count = len(data.companies)
        data.companies = [c for c in data.companies if c.id != company_id]
        if len(data.companies) == original_count:
            return False

        data.total_companies = len(data.companies)
        self.save_scraped_data(data)
        return True
