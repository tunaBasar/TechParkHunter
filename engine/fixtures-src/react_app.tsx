// Sentetik fixture uygulaması: gerçek react-select (Greenhouse'un kullandığı kütüphane, aynı classNamePrefix),
// React ile ARIA combobox/listbox ve Ashby tarzı evet/hayır buton grubu. scripts/make-fixtures.mjs ile derlenir.
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import Select from "react-select";

const COUNTRIES = ["Germany", "Netherlands", "Turkey", "United Kingdom"].map((c) => ({ value: c, label: c }));
const SPONSOR = [{ value: "y", label: "Yes" }, { value: "n", label: "No" }];
const LEVELS = ["Junior", "Mid", "Senior"];

function AriaCombo({ id, label }: { id: string; label: string }) {
  const [open, setOpen] = useState(false);
  const [val, setVal] = useState("");
  return (
    <div className="field">
      <span id={id + "-label"}>{label}</span>
      <button type="button" id={id} role="combobox" aria-expanded={open} aria-controls={id + "-list"}
        aria-labelledby={id + "-label"} aria-required="true" onClick={() => setOpen(!open)}>{val || "Select..."}</button>
      {open && (
        <ul role="listbox" id={id + "-list"}>
          {LEVELS.map((l) => (
            <li key={l} role="option" aria-selected={val === l} onClick={() => { setVal(l); setOpen(false); }}>{l}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function YesNo({ name, label }: { name: string; label: string }) {
  const [v, setV] = useState<string | null>(null);
  return (
    <div className="ashby-application-form-field-entry">
      <label className="ashby-application-form-question-title _required" htmlFor={name}>{label}</label>
      <div className="ashby-application-form-input-yesno">
        {/* tipsiz <button>: form içinde varsayılan olarak gönderici; motor gönderimi engellemeli */}
        <button aria-pressed={v === "yes"} onClick={(e) => { e.preventDefault(); setV("yes"); }}>Yes</button>
        <button aria-pressed={v === "no"} onClick={(e) => { e.preventDefault(); setV("no"); }}>No</button>
        <input type="checkbox" tabIndex={-1} name={name} checked={v === "yes"} readOnly style={{ display: "none" }} />
      </div>
    </div>
  );
}

function App() {
  const [country, setCountry] = useState<any>(null);
  return (
    <form id="application-form" onSubmit={(e) => { e.preventDefault(); (window as any).__submitted = ((window as any).__submitted || 0) + 1; }}>
      <div><label htmlFor="first_name">First Name</label><input id="first_name" name="first_name" /></div>
      <div><label htmlFor="email">Email</label><input id="email" name="email" type="email" /></div>
      <div className="select__container">
        <label id="question_country-label" htmlFor="question_country">What is your current country of residence?*</label>
        <Select inputId="question_country" classNamePrefix="select" options={COUNTRIES} value={country} onChange={setCountry}
          aria-labelledby="question_country-label" required />
      </div>
      <div className="select__container">
        <label id="question_sponsor-label" htmlFor="question_sponsor">Will you now or in the future require sponsorship?*</label>
        <Select inputId="question_sponsor" classNamePrefix="select" options={SPONSOR} aria-labelledby="question_sponsor-label" />
      </div>
      <div className="select__container">
        <label id="question_pets-label" htmlFor="question_pets">Favourite office pet?</label>
        <Select inputId="question_pets" classNamePrefix="select" options={[{ value: "c", label: "Cat" }, { value: "d", label: "Dog" }]} aria-labelledby="question_pets-label" />
      </div>
      <AriaCombo id="level" label="Seniority level" />
      <YesNo name="eu_tz" label="Are you based in a EU or equivalent timezone?" />
      <button type="submit">Submit application</button>
    </form>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
