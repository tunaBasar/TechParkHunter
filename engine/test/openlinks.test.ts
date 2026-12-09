import { describe, expect, it } from "vitest";
import { fixture, setup, settle } from "./helpers";

const URL_ = "https://weworkremotely.com/remote-jobs/gitlab-backend-engineer-python-ai-enginee";

describe("open_links", () => {
  it("form yokken görünür başvuru bağlantıları: OPEN_WORDS önce, en çok 3, dışlananlar yok", async () => {
    const { t } = setup(fixture("wwr_listing_synthetic.html"), URL_);
    await settle();
    const h = t.last("hello");
    expect(h.form).toBeNull();
    expect(h.open_links).toEqual([
      { text: "Apply for this position", href: "https://careers.example.com/apply/9" },
      { text: "Başvuru formu", href: "https://jobs.example.com/form" },
      { text: "Apply for this position", href: "https://other.example.com/x" },
    ]);
  });

  it("Apply now yalnız bağlantıysa ve OPEN_WORDS eşleşmesi yoksa gelir; javascript/mailto/#hash/aynı sayfa/gizli/buton yok", async () => {
    const html = `<html><body><a href="mailto:a@b.co">Apply for this job</a><a href="javascript:x()">Apply for this job</a>
      <a href="#top">Apply for this job</a><a href="${URL_}#x">Apply for this job</a>
      <a style="display:none" href="https://x.example.com/h">Apply for this job</a>
      <button>Apply for this job</button><a href="https://x.example.com/a">Apply now</a></body></html>`;
    const { t } = setup(html, URL_);
    await settle();
    expect(t.last("hello").open_links).toEqual([{ text: "Apply now", href: "https://x.example.com/a" }]);
  });

  it("form olan sayfada open_links yok", async () => {
    const { t } = setup(fixture("greenhouse_gitlab.html"), "https://job-boards.greenhouse.io/gitlab/jobs/1");
    await settle();
    const h = t.last("hello");
    expect(h.form).toBeTruthy();
    expect(h.open_links).toBeUndefined();
  });

  it("yalnız buton olan sayfada open_links yok", async () => {
    const { t } = setup(`<html><body><button>Apply for this position</button><input type="submit" value="Apply for this job"></body></html>`, URL_);
    await settle();
    const h = t.last("hello");
    expect(h.form).toBeNull();
    expect(h.open_links ?? []).toEqual([]);
  });

  it("oturum kilidi: Apply bağlantısı giriş/kayıt sayfasına gidiyorsa open_links boş", async () => {
    const html = `<html><body><a href="/login?next=/remote-jobs/x">Apply for this position</a>
      <a href="https://weworkremotely.com/users/sign_in">Apply for this position</a>
      <a href="/sign-up">Apply now</a></body></html>`;
    const { t } = setup(html, URL_);
    await settle();
    expect(t.last("hello").open_links ?? []).toEqual([]);
  });
});
