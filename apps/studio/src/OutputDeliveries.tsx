import { useEffect, useState } from "react";
import { Button, Notice } from "./components";
import { request, type PageProps } from "./types";

export type OutputDestination = {
  id: string;
  label: string;
  provider?: string;
  access_mode?: string;
  enabled: boolean;
};
type Company = {
  external_id: string;
  name: string;
  eligible: boolean;
  valid_until: string | null;
};
type Package = {
  id: string;
  package_id: string;
  company_code: string;
  source_instance_id: string;
  fiscal_period: string;
  file_count: number;
  reviewed_at: string | null;
};
type Job = {
  id: string;
  company_code: string;
  fiscal_period: string;
  repository_label: string;
  state: string;
  attempts: number;
  error_code: string | null;
  lease_until: string | null;
  receipt: {
    verified: boolean;
    cloud_sync: string;
    resource_id: string;
  } | null;
};
const states: Record<string, string> = {
  queued: "Na fila",
  running: "Entregando",
  succeeded: "Cópia verificada",
  blocked: "Revisar acesso ou pacote",
  failed: "Falhou",
};

export default function OutputDeliveries({
  snapshot,
  run,
  busy,
  destinations,
}: PageProps & { destinations: OutputDestination[] }) {
  const sources = snapshot.instances.filter(
    (i) => i.connector_id === "alterdata.postgres" && i.enabled,
  );
  const [source, setSource] = useState(sources[0]?.id || "");
  const [company, setCompany] = useState("");
  const [companies, setCompanies] = useState<Company[]>([]);
  const [packages, setPackages] = useState<Package[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selected, setSelected] = useState("");
  const [destination, setDestination] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [clock, setClock] = useState(Date.now);
  const [error, setError] = useState("");
  const current = companies.filter(
    (c) => c.eligible && c.valid_until && Date.parse(c.valid_until) > clock,
  );
  const selectedPackage = packages.find(
    (p) =>
      p.id === selected &&
      p.source_instance_id === source &&
      p.company_code === company,
  );
  const active = current.some((c) => c.external_id === company);
  const outputs = destinations.filter(
    (r) => r.enabled && ["output", "both"].includes(r.access_mode || "input"),
  );
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [p, j] = await Promise.all([
          request<{ packages: Package[] }>("repository.output.packages"),
          request<{ jobs: Job[] }>("repository.output.jobs"),
        ]);
        if (alive) {
          setPackages(p.packages);
          setJobs(j.jobs);
          setClock(Date.now());
        }
      } catch {
        if (alive) setError("Não foi possível atualizar a fila de saída.");
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 2500);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    let alive = true;
    setCompany("");
    setCompanies([]);
    setSelected("");
    setConfirmed(false);
    if (source)
      void request<{ companies: Company[] }>("source.companies", { id: source })
        .then((r) => {
          if (alive) setCompanies(r.companies);
        })
        .catch(() => {
          if (alive)
            setError(
              "Atualize a atividade das empresas antes de entregar pacotes.",
            );
        });
    return () => {
      alive = false;
    };
  }, [source]);
  const refreshActivity = async () => {
    if (!(await run("source.provider.refresh", { id: source }))) return;
    try {
      const r = await request<{ companies: Company[] }>("source.companies", {
        id: source,
      });
      setCompanies(r.companies);
      setClock(Date.now());
      setError("");
    } catch {
      setCompanies([]);
      setError("Não foi possível confirmar a atividade.");
    }
  };
  return (
    <section className="panel documents-panel">
      <h2>Entregar pacotes</h2>
      <p>
        Selecione um pacote com manifesto e validações, confira a empresa e a
        competência e escolha um destino autorizado para saída.
      </p>
      <Notice>
        Documentos aguardando conferência não são pacotes aprovados. A revisão
        abaixo registra sua confirmação; a validação do manifesto também é
        repetida pelo aplicativo.
      </Notice>
      {error && (
        <p role="alert" className="field-error">
          {error}
        </p>
      )}
      <div className="form-grid">
        <label>
          Fonte do pacote
          <select
            value={source}
            onChange={(e) => setSource(e.target.value)}
            disabled={busy}
          >
            <option value="">Selecione a fonte</option>
            {sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Empresa do pacote
          <select
            value={company}
            onChange={(e) => {
              setCompany(e.target.value);
              setSelected("");
              setConfirmed(false);
            }}
            disabled={busy || !current.length}
          >
            <option value="">Selecione a empresa ativa</option>
            {current.map((c) => (
              <option key={c.external_id} value={c.external_id}>
                {c.external_id} · {c.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="connector-toolbar">
        <Button
          variant="quiet"
          disabled={busy || !source}
          onClick={() => void refreshActivity()}
        >
          Atualizar atividade para saída
        </Button>
        <Button
          variant="secondary"
          disabled={busy || !active}
          onClick={async () => {
            const r = await run<{ id?: string }>(
              "repository.output.select-package",
              { source_instance_id: source, company_code: company },
            );
            if (r?.id) {
              setSelected(r.id);
              setConfirmed(false);
              try {
                const p = await request<{ packages: Package[] }>(
                  "repository.output.packages",
                );
                setPackages(p.packages);
              } catch {
                setError(
                  "Atualize a página para consultar o pacote importado.",
                );
              }
            }
          }}
        >
          Selecionar manifesto do pacote
        </Button>
      </div>
      <label>
        Pacote para entrega
        <select
          value={selectedPackage?.id || ""}
          disabled={busy}
          onChange={(e) => {
            setSelected(e.target.value);
            setConfirmed(false);
          }}
        >
          <option value="">Selecione um pacote importado</option>
          {packages
            .filter(
              (p) =>
                p.source_instance_id === source && p.company_code === company,
            )
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.package_id} · {p.fiscal_period} · {p.file_count} arquivos
              </option>
            ))}
        </select>
      </label>
      {selectedPackage && (
        <>
          <p>
            Empresa: <strong>{selectedPackage.company_code}</strong> ·
            Competência: <strong>{selectedPackage.fiscal_period}</strong>
          </p>
          {!selectedPackage.reviewed_at && (
            <>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(e) => setConfirmed(e.target.checked)}
                />
                Revisei a empresa, a competência e as validações do pacote para
                esta entrega.
              </label>
              <Button
                disabled={busy || !active || !confirmed}
                onClick={async () => {
                  if (
                    await run(
                      "repository.output.review",
                      { id: selectedPackage.id, confirmed: true },
                      "Revisão do pacote registrada.",
                    )
                  ) {
                    try {
                      const p = await request<{ packages: Package[] }>(
                        "repository.output.packages",
                      );
                      setPackages(p.packages);
                    } catch {
                      setError("Não foi possível atualizar a revisão.");
                    }
                  }
                }}
              >
                Confirmar revisão
              </Button>
            </>
          )}
          {selectedPackage.reviewed_at && (
            <Notice>
              Revisão registrada. O pacote será verificado novamente antes da
              entrega.
            </Notice>
          )}
        </>
      )}
      <label>
        Destino de saída
        <select
          value={destination}
          onChange={(e) => setDestination(e.target.value)}
          disabled={busy}
        >
          <option value="">Selecione uma pasta autorizada para saída</option>
          {outputs.map((r) => (
            <option key={r.id} value={r.id}>
              {r.label}
            </option>
          ))}
        </select>
      </label>
      {!outputs.length && (
        <p>
          Use Adicionar pasta e escolha “Saída” ou “Entrada e saída” em Uso da
          pasta.
        </p>
      )}
      <Button
        disabled={
          busy ||
          !active ||
          !selectedPackage?.reviewed_at ||
          !outputs.some((r) => r.id === destination)
        }
        onClick={() =>
          void run(
            "repository.output.queue",
            { repository_id: destination, package_id: selectedPackage!.id },
            "Entrega adicionada à fila. Inicie quando estiver pronto.",
          )
        }
      >
        Adicionar entrega à fila
      </Button>
      {!!jobs.length && (
        <>
          <h3>Fila de saída e recibos</h3>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Empresa / competência</th>
                  <th>Destino</th>
                  <th>Situação</th>
                  <th>Ação</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td>
                      {job.company_code} · {job.fiscal_period}
                    </td>
                    <td>{job.repository_label}</td>
                    <td>
                      {states[job.state] || job.state}
                      {job.receipt?.verified && (
                        <p>
                          {job.receipt.cloud_sync === "unconfirmed"
                            ? "Cópia local verificada. Sincronização com a nuvem ainda não confirmada."
                            : "Arquivos de destino relidos e verificados."}
                        </p>
                      )}
                      {job.error_code && (
                        <p>
                          {job.error_code ===
                          "CURRENT_COMPANY_ELIGIBILITY_REQUIRED"
                            ? "Atualize a atividade da empresa para retomar."
                            : "Confira o pacote, o acesso e a versão do destino antes de retomar."}
                        </p>
                      )}
                    </td>
                    <td>
                      {job.state === "queued" && (
                        <Button
                          disabled={busy}
                          onClick={() =>
                            void run(
                              "repository.output.start",
                              { id: job.id },
                              "Entrega iniciada. Acompanhe o recibo nesta fila.",
                            )
                          }
                        >
                          Iniciar entrega
                        </Button>
                      )}
                      {["failed", "blocked", "running"].includes(job.state) &&
                        job.attempts < 3 &&
                        (job.state !== "running" ||
                          Boolean(
                            job.lease_until &&
                            Date.parse(job.lease_until) <= clock,
                          )) &&
                        ![
                          "OUTPUT_PACKAGE_CHANGED",
                          "REPOSITORY_ROOT_CHANGED",
                          "OUTPUT_DESTINATION_CONFLICT",
                        ].includes(job.error_code || "") && (
                          <Button
                            variant="quiet"
                            disabled={busy}
                            onClick={() =>
                              void run(
                                "repository.output.retry",
                                { id: job.id },
                                "Entrega recolocada na fila.",
                              )
                            }
                          >
                            Retomar entrega
                          </Button>
                        )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
