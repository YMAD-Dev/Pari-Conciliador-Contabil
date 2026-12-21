import { useEffect, useState } from "react";
import { Button, Notice } from "./components";
import { request, type Run } from "./types";

type Job = {
  id: string;
  repository_id: string;
  state: string;
  pages: number;
  error_code: string | null;
  lease_until: string | null;
};
type Entry = {
  resource_id: string;
  parent_id: string;
  name: string;
  size: number;
  available: number;
};
export default function RepositoryIndex({
  id,
  run,
  busy,
  browse,
}: {
  id: string;
  run: Run;
  busy: boolean;
  browse: (folder: string) => void;
}) {
  const [jobs, setJobs] = useState<Job[]>([]),
    [entries, setEntries] = useState<Entry[]>([]),
    [query, setQuery] = useState("");
  const [known, setKnown] = useState<number | null>(null),
    [error, setError] = useState(""),
    [clock, setClock] = useState(Date.now);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [j, r] = await Promise.all([
          request<{ jobs: Job[] }>("repository.index.jobs"),
          request<{ resources: Entry[]; known: number }>(
            "repository.index.resources",
            { id, query },
          ),
        ]);
        if (alive) {
          setJobs(j.jobs.filter((job) => job.repository_id === id));
          setEntries(r.resources);
          setKnown(r.known);
          setClock(Date.now());
          setError("");
        }
      } catch {
        if (alive) setError("Não foi possível consultar o índice desta pasta.");
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 2500);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [id, query]);
  const latest = jobs[0];
  return (
    <section className="panel documents-panel">
      <h2>Índice de documentos</h2>
      <Notice>
        Atualização manual de nomes, tamanhos e versões em subpastas. Esta etapa
        não lê o conteúdo e não confirma a empresa dos documentos.
      </Notice>
      {error && (
        <p role="alert" className="field-error">
          {error}
        </p>
      )}
      <Button
        disabled={busy || latest?.state === "running"}
        onClick={async () => {
          const job = await run<{ id: string; state: string }>(
            "repository.index.queue",
            { id },
          );
          if (job?.state === "queued")
            await run(
              "repository.index.start",
              { id: job.id },
              "Indexação de metadados iniciada.",
            );
        }}
      >
        Atualizar índice de pastas
      </Button>
      {latest && (
        <p>
          {latest.state === "succeeded"
            ? "Índice atualizado"
            : latest.state === "queued"
              ? "Indexação aguarda continuação"
              : latest.state === "running"
                ? "Indexação em andamento"
                : "Indexação precisa de revisão"}{" "}
          · {latest.pages} páginas consultadas
        </p>
      )}
      {latest?.state === "queued" && (
        <Button
          variant="secondary"
          disabled={busy}
          onClick={() =>
            void run(
              "repository.index.start",
              { id: latest.id },
              "Indexação retomada do último checkpoint.",
            )
          }
        >
          Continuar indexação
        </Button>
      )}
      {latest?.state === "running" &&
        latest.lease_until &&
        Date.parse(latest.lease_until) <= clock && (
          <Button
            variant="quiet"
            disabled={busy}
            onClick={async () => {
              if (await run("repository.index.resume", { id: latest.id }))
                await run("repository.index.start", { id: latest.id });
            }}
          >
            Retomar indexação interrompida
          </Button>
        )}
      {latest?.error_code && (
        <p>
          Confira a disponibilidade da pasta e inicie uma nova atualização. O
          último índice completo foi preservado.
        </p>
      )}
      <label>
        Buscar no índice
        <input
          type="search"
          value={query}
          maxLength={100}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      <p>
        {known === null
          ? "Índice ainda não consultado."
          : `${known} documentos conhecidos. Exibindo até 100 resultados da busca.`}
      </p>
      {!!entries.length && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Documento</th>
                <th>Origem</th>
                <th>Ação</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.resource_id}>
                  <td>{entry.name}</td>
                  <td>
                    {entry.available
                      ? "Vista na última atualização"
                      : "Não localizada na última atualização"}
                  </td>
                  <td>
                    <Button
                      variant="quiet"
                      disabled={busy || !entry.available}
                      onClick={() => browse(entry.parent_id)}
                    >
                      Localizar pasta
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
