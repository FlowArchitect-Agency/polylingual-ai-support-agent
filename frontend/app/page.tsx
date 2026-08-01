"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

type Language = "en" | "fr";
type Resolution = {
  ticket_id: string;
  language: Language;
  status: "auto_resolved" | "needs_human";
  confidence: number;
  answer: string;
  summary: string;
  citations: { title: string; excerpt: string; score: number; language: Language }[];
  actions_taken: string[];
  cost: { input_tokens: number; output_tokens: number; estimated_usd: number };
  latency_ms: number;
  trace_id: string;
};

type MetricsOverview = {
  tickets_processed: number;
  auto_resolved: number;
  human_review: number;
  auto_resolution_rate: number;
  average_confidence: number;
  average_latency_ms: number;
  total_estimated_cost_usd: number;
  language_breakdown: Record<Language, number>;
};

type RecentTicket = {
  ticket_id: string;
  channel: "web" | "slack" | "zendesk" | "email";
  language: Language;
  subject: string;
  status: "auto_resolved" | "needs_human";
  confidence: number;
  summary: string;
  latency_ms: number;
  created_at: string;
};

const examples = {
  en: {
    subject: "Where is my order?",
    message: "Hello, I placed my order yesterday. When will it arrive and where can I find the tracking link?",
  },
  fr: {
    subject: "Où est ma commande ?",
    message: "Bonjour, j'ai passé ma commande hier. Quand sera-t-elle livrée et où puis-je trouver le lien de suivi ?",
  },
};

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api/v1";

function formatUsd(value: number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 4,
  }).format(value);
}

function formatLatency(value: number) {
  return value >= 1000 ? `${(value / 1000).toFixed(1)}s` : `${value}ms`;
}

export default function Home() {
  const [language, setLanguage] = useState<Language>("en");
  const [subject, setSubject] = useState(examples.en.subject);
  const [message, setMessage] = useState(examples.en.message);
  const [resolution, setResolution] = useState<Resolution | null>(null);
  const [metrics, setMetrics] = useState<MetricsOverview | null>(null);
  const [recentTickets, setRecentTickets] = useState<RecentTicket[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isRefreshingOperations, setIsRefreshingOperations] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [operationsError, setOperationsError] = useState<string | null>(null);

  const copy = useMemo(
    () =>
      language === "fr"
        ? {
            label: "SYSTEME DE SUPPORT / CAS 01",
            headline: "Un agent qui montre son travail.",
            introduction:
              "Chaque reponse est une decision documentee : langue, sources, cout, niveau de confiance et transmission humaine si necessaire.",
            caseLabel: "NOUVEAU DOSSIER CLIENT",
            subject: "Objet",
            message: "Demande du client",
            resolve: "Lancer l'analyse",
            resolving: "Verification des sources...",
            evidence: "PIECES CONSULTEES",
            decision: "DECISION",
            auto: "RESOLU PAR L'AGENT",
            review: "TRANSMIS A UN HUMAIN",
            empty: "Envoyez un ticket pour voir le raisonnement, les preuves et la decision de routage.",
            answerIn: "Reponse en francais",
            operations: "VUE D'ENSEMBLE DES OPERATIONS",
            refresh: "ACTUALISER",
            processed: "DOSSIERS TRAITES",
            autoRate: "RESOLUTION AUTO",
            confidence: "CONFIANCE MOYENNE",
            latency: "LATENCE MOYENNE",
            cases: "DOSSIERS RECENTS",
            emptyCases: "Aucun dossier enregistre. Lancez une analyse pour alimenter le registre.",
            database: "DONNEES PERSISTANTES / POSTGRESQL",
          }
        : {
            label: "SUPPORT SYSTEMS / CASE 01",
            headline: "An agent that shows its work.",
            introduction:
              "Every answer is an accountable decision: language, evidence, cost, confidence, and a human handoff when the system does not know enough.",
            caseLabel: "NEW CUSTOMER CASE",
            subject: "Subject",
            message: "Customer message",
            resolve: "Run case analysis",
            resolving: "Verifying evidence...",
            evidence: "EVIDENCE REVIEWED",
            decision: "DECISION",
            auto: "AGENT RESOLVED",
            review: "HUMAN REVIEW",
            empty: "Submit a ticket to inspect the reasoning trail, evidence, and routing decision.",
            answerIn: "Answer in English",
            operations: "OPERATIONS OVERVIEW",
            refresh: "REFRESH",
            processed: "CASES PROCESSED",
            autoRate: "AUTO-RESOLUTION",
            confidence: "AVERAGE CONFIDENCE",
            latency: "AVERAGE LATENCY",
            cases: "RECENT CASES",
            emptyCases: "No cases recorded yet. Run an analysis to populate the ledger.",
            database: "PERSISTED DATA / POSTGRESQL",
          },
    [language],
  );

  const evidence = resolution?.citations ?? [
    {
      title: language === "fr" ? "Base de connaissances prete" : "Knowledge base ready",
      excerpt:
        language === "fr"
          ? "Les sources semantiques apparaitront ici apres l'analyse du ticket."
          : "Semantic source matches will appear here after the ticket is analysed.",
      score: 0,
      language,
    },
  ];
  const liveMetrics = metrics?.tickets_processed ? metrics : null;

  useEffect(() => {
    void refreshOperations();
  }, []);

  async function refreshOperations() {
    setIsRefreshingOperations(true);
    setOperationsError(null);
    try {
      const [metricsResponse, ticketsResponse] = await Promise.all([
        fetch(`${apiBase}/metrics/overview`),
        fetch(`${apiBase}/tickets/recent?limit=6`),
      ]);
      if (!metricsResponse.ok || !ticketsResponse.ok) {
        throw new Error("The operations data is unavailable.");
      }
      setMetrics((await metricsResponse.json()) as MetricsOverview);
      setRecentTickets((await ticketsResponse.json()) as RecentTicket[]);
    } catch (requestError) {
      setOperationsError(
        requestError instanceof Error ? requestError.message : "Unable to load operations data.",
      );
    } finally {
      setIsRefreshingOperations(false);
    }
  }

  function changeLanguage(nextLanguage: Language) {
    setLanguage(nextLanguage);
    setSubject(examples[nextLanguage].subject);
    setMessage(examples[nextLanguage].message);
    setResolution(null);
    setError(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsLoading(true);
    setError(null);
    try {
      const response = await fetch(`${apiBase}/tickets/resolve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ subject, message, language, channel: "web" }),
      });
      if (!response.ok) throw new Error(`The support API returned ${response.status}.`);
      setResolution((await response.json()) as Resolution);
      await refreshOperations();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Unable to reach the support API.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <main className="casebook">
      <span className="sr-only">PolyLingual evidence-first support casework demo</span>
      <header className="topline">
        <a className="wordmark" href="#case" aria-label="PolyLingual home">
          <span>POLY</span><i />LINGUAL
        </a>
        <div className="topline-center"><span className="live-square" /> GLM 5.2 / RAG / HUMAN-IN-THE-LOOP</div>
        <div className="language-switch" aria-label="Interface language">
          <Button type="button" className={language === "en" ? "selected" : ""} onClick={() => changeLanguage("en")}>EN</Button>
          <Button type="button" className={language === "fr" ? "selected" : ""} onClick={() => changeLanguage("fr")}>FR</Button>
        </div>
      </header>

      <section className="masthead" id="case">
        <div className="masthead-meta"><p>{copy.label}</p><span>UTC+02 / LIVE DEMO</span></div>
        <div className="masthead-main">
          <h1>{copy.headline}</h1>
          <p>{copy.introduction}</p>
        </div>
        <aside className="margin-note">
          <span>OPERATING PRINCIPLE</span>
          <strong>Confidence is not an answer.</strong>
          <p>Answers are grounded in retrievable evidence or the case is escalated.</p>
        </aside>
      </section>

      <section className="system-band" aria-label="System status">
        <div><span>01</span> INGEST / WEB + SLACK + ZENDESK + EMAIL</div>
        <div><span>02</span> RETRIEVE / POSTGRES + PGVECTOR</div>
        <div><span>03</span> REASON / GLM 5.2 + LANGCHAIN</div>
        <div><span>04</span> TRACE / PROMETHEUS + GRAFANA</div>
      </section>

      <section className="operations-deck" id="operations" aria-label="Operations overview">
        <div className="operations-heading">
          <div><span>{copy.operations}</span><b>00</b></div>
          <p>{copy.database}</p>
          <Button type="button" onClick={refreshOperations} disabled={isRefreshingOperations}>
            {isRefreshingOperations ? "..." : copy.refresh}<span aria-hidden="true">↻</span>
          </Button>
        </div>
        <div className="operations-grid">
          <div className="operations-metrics">
            <article><span>{copy.processed}</span><strong>{liveMetrics ? liveMetrics.tickets_processed : "--"}</strong><small>{liveMetrics ? `${liveMetrics.language_breakdown.en ?? 0} EN / ${liveMetrics.language_breakdown.fr ?? 0} FR` : "AWAITING TRAFFIC"}</small></article>
            <article><span>{copy.autoRate}</span><strong>{liveMetrics ? `${Math.round(liveMetrics.auto_resolution_rate * 100)}%` : "--"}</strong><small>{liveMetrics ? `${liveMetrics.auto_resolved} AUTO / ${liveMetrics.human_review} REVIEW` : "CONFIDENCE GATE / 78%"}</small></article>
            <article><span>{copy.confidence}</span><strong>{liveMetrics ? `${Math.round(liveMetrics.average_confidence * 100)}%` : "--"}</strong><small>{liveMetrics ? "CONFIDENCE GATE / 78%" : "EVIDENCE-FIRST ROUTING"}</small></article>
            <article><span>{copy.latency}</span><strong>{liveMetrics ? formatLatency(liveMetrics.average_latency_ms) : "--"}</strong><small>{liveMetrics ? "LIVE NVIDIA NIM ROUTE" : "READY FOR A LIVE CASE"}</small></article>
          </div>
          <aside className="case-ledger">
            <div className="ledger-heading"><span>{copy.cases}</span><strong>{recentTickets.length.toString().padStart(2, "0")}</strong></div>
            {operationsError && <p className="ledger-message">{operationsError}</p>}
            {!operationsError && recentTickets.length === 0 && <p className="ledger-message">{copy.emptyCases}</p>}
            <ol>
              {recentTickets.map((ticket) => <li key={ticket.ticket_id}>
                <div><Badge className={ticket.status}>{ticket.status === "auto_resolved" ? "AUTO" : "REVIEW"}</Badge><span>{ticket.language.toUpperCase()} / {ticket.channel.toUpperCase()}</span></div>
                <strong>{ticket.subject}</strong>
                <p>{ticket.summary}</p>
                <small>{Math.round(ticket.confidence * 100)}% CONF. / {formatLatency(ticket.latency_ms)}</small>
              </li>)}
            </ol>
          </aside>
        </div>
      </section>

      <section className="case-grid" aria-label="Customer support casework">
        <form className="intake-sheet" onSubmit={submit}>
          <div className="section-cap"><span>CASE INTAKE</span><b>01</b></div>
          <div className="case-stamp"><span>POLYLINGUAL</span><strong>{copy.caseLabel}</strong><em>Channel: WEB</em></div>
          <label><span>SUBJECT / 001</span><Input value={subject} onChange={(event) => setSubject(event.target.value)} required minLength={3} /></label>
          <label><span>MESSAGE / 002</span><Textarea value={message} onChange={(event) => setMessage(event.target.value)} required minLength={3} rows={7} /></label>
          <div className="intake-foot"><p>{copy.answerIn}<br /><b>Confidence gate: 78%</b></p><Button type="submit" disabled={isLoading}>{isLoading ? copy.resolving : copy.resolve}<span aria-hidden="true">↗</span></Button></div>
        </form>

        <article className="analysis-terminal" aria-live="polite">
          <div className="terminal-head"><span>ANALYSIS PIPELINE</span><span>{isLoading ? "RUNNING" : resolution ? "COMPLETE" : "STANDBY"}</span></div>
          <div className="signal-field" aria-hidden="true"><span /><span /><span /><span /><span /><span /><span /><span /><span /><span /><span /><span /></div>
          <ol className="pipeline-log">
            <li className="done"><b>01</b><span>LANGUAGE SIGNAL</span><strong>{language === "fr" ? "FR-FR" : "EN-US"}</strong></li>
            <li className={isLoading || resolution ? "done" : ""}><b>02</b><span>SEMANTIC RETRIEVAL</span><strong>{resolution ? `${resolution.citations.length} MATCHES` : "AWAITING CASE"}</strong></li>
            <li className={isLoading || resolution ? "done" : ""}><b>03</b><span>MODEL DELIBERATION</span><strong>{resolution ? "TRACE STORED" : "GLM 5.2 / READY"}</strong></li>
            <li className={resolution ? "done" : ""}><b>04</b><span>ROUTING DECISION</span><strong>{resolution ? resolution.status.replace("_", " ").toUpperCase() : "PENDING"}</strong></li>
          </ol>
          <div className="terminal-foot"><span>MODE / {resolution ? "EVIDENCE-FIRST" : "READY"}</span><span>NO UNSOURCED CLAIMS</span></div>
        </article>

        <aside className="evidence-rail">
          <div className="section-cap"><span>{copy.evidence}</span><b>02</b></div>
          <div className="evidence-rule"><span>KB</span><i /></div>
          {evidence.slice(0, 3).map((citation, index) => <article className="evidence-card" key={`${citation.title}-${index}`}>
            <div><Badge>{String(index + 1).padStart(2, "0")}</Badge><span>{citation.language.toUpperCase()}</span></div>
            <h2>{citation.title}</h2>
            <p>{citation.excerpt}</p>
            <strong>{citation.score ? `${Math.round(citation.score * 100)}% MATCH` : "ON HOLD"}</strong>
          </article>)}
        </aside>
      </section>

      <section className="decision-sheet" aria-live="polite">
        <div className="decision-label"><span>{copy.decision}</span><b>03</b></div>
        {!resolution && !error && <div className="decision-empty"><p>{copy.empty}</p><span>STATUS / STANDBY</span></div>}
        {error && <div className="decision-error"><strong>CASE CONNECTION INTERRUPTED</strong><p>{error}</p><span>Start the local services, then re-run this case.</span></div>}
        {resolution && <div className="decision-content">
          <div className="verdict"><Badge className={resolution.status}>{resolution.status === "auto_resolved" ? copy.auto : copy.review}</Badge><span>{resolution.summary}</span></div>
          <div className="decision-answer"><p>{resolution.answer}</p></div>
          <div className="case-metrics"><div><span>CONFIDENCE</span><strong>{Math.round(resolution.confidence * 100)}<small>%</small></strong></div><div><span>LATENCY</span><strong>{resolution.latency_ms}<small>ms</small></strong></div><div><span>MODEL COST</span><strong>{formatUsd(resolution.cost.estimated_usd)}</strong></div><div><span>TRACE</span><strong className="trace-code">{resolution.trace_id.slice(-8).toUpperCase()}</strong></div></div>
        </div>}
      </section>

      <footer className="case-footer"><span>BUILT FOR SUPPORT TEAMS THAT NEED TO EXPLAIN EVERY AUTOMATION.</span><span>FR / EN / CET</span></footer>
    </main>
  );
}
