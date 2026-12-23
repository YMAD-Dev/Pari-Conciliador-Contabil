import IntegrationLogo from './IntegrationLogo';
import { useEffect, useState } from "react";
import { Button, Dialog, Notice } from "./components";
import { request, type PageProps } from "./types";

type Connection = {
  id: string;
  label: string;
  provider: string;
  status: string;
  message: string;
  bound: boolean;
};
type Folder = { drive_id: string; id: string; name: string };
const states: Record<string, string> = {
  connected: "Conta autorizada",
  waiting: "Aguardando o navegador",
  connecting: "Conectando",
  disconnected: "Entrada necessária",
  error: "Revisar autorização",
};

export default function CloudRepositories({ run, busy, hiddenIds=[], onCount }: PageProps & {hiddenIds?:string[];onCount?:(count:number)=>void}) {
  const [detailsId,setDetailsId]=useState('');
  const [connections, setConnections] = useState<Connection[]>([]);
  const [open, setOpen] = useState(false);
  const [label, setLabel] = useState("Documentos Microsoft 365");
  const [clientId, setClientId] = useState("");
  const [tenant, setTenant] = useState("organizations");
  const [provider, setProvider] = useState("onedrive");
  const [mode, setMode] = useState("input");
  const [site, setSite] = useState("");
  const [error, setError] = useState("");
  const [choosing, setChoosing] = useState<Connection | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [current, setCurrent] = useState<Folder | null>(null);
  const [history, setHistory] = useState<(Folder | null)[]>([]);
  const [next, setNext] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const result = await request<{ connections: Connection[] }>(
          "microsoft365.list",
        );
        if (alive) setConnections(result.connections);
      } catch {
        if (alive)
          setError("Não foi possível consultar as conexões Microsoft 365.");
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 2500);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);
  const visible=connections.filter(c=>!hiddenIds.includes(c.id));
  useEffect(()=>{onCount?.(visible.length);},[visible.length,onCount]);
  const roots = async (connection: Connection) => {
    const result = await run<{ folders: Folder[] }>("microsoft365.roots", {
      id: connection.id,
    });
    if (result) {
      setDetailsId('');setChoosing(connection);
      setFolders(result.folders);
      setCurrent(null);
      setHistory([]);
      setNext(null);
    }
  };
  const browse = async (folder: Folder, cursor: string | null = null) => {
    if (!choosing) return;
    const result = await run<{ folders: Folder[]; next_cursor: string | null }>(
      "microsoft365.folders",
      {
        id: choosing.id,
        drive_id: folder.drive_id,
        folder_id: folder.id,
        cursor,
      },
    );
    if (result) {
      setCurrent(folder);
      setFolders(result.folders);
      setNext(result.next_cursor);
    }
  };
  return (
    <section className="cloud-integrations" aria-label="Microsoft 365">
      <div className="connector-toolbar">
        <h2>OneDrive e SharePoint</h2>
        <Button
          variant="secondary"
          disabled={busy}
          onClick={() => setOpen(true)}
        >
          Adicionar Microsoft 365
        </Button>
      </div>
      {error && (
        <p role="alert" className="field-error">
          {error}
        </p>
      )}
      <div className="connector-list documents-cloud-grid">{visible.map(connection=><article className="panel connector-instance" key={connection.id}>
        <IntegrationLogo name={connection.provider}/><h2>{connection.label}</h2><p>{states[connection.status]||connection.status}{connection.bound?' · Pasta selecionada':''}</p>
        <Button variant="secondary" onClick={()=>setDetailsId(connection.id)}>Detalhes de {connection.label}</Button>
        {detailsId===connection.id&&<Dialog drawer title={connection.label} onClose={()=>setDetailsId('')} busy={busy}><p>{connection.message}</p>
          <div className="connector-toolbar">
            {connection.status !== "connected" && (
              <Button
                disabled={
                  busy || ["waiting", "connecting"].includes(connection.status)
                }
                onClick={() =>
                  void run(
                    "microsoft365.connect",
                    { id: connection.id },
                    "Continue a autorização no navegador.",
                  )
                }
              >
                Entrar na Microsoft
              </Button>
            )}
            {connection.status === "connected" && !connection.bound && (
              <Button disabled={busy} onClick={() => void roots(connection)}>
                Escolher biblioteca e pasta
              </Button>
            )}
            {["connected", "waiting", "connecting"].includes(
              connection.status,
            ) && (
              <Button
                variant="quiet"
                disabled={busy}
                onClick={() =>
                  void run(
                    "microsoft365.disconnect",
                    { id: connection.id },
                    "Autorização local revogada.",
                  )
                }
              >
                Desconectar Microsoft 365
              </Button>
            )}
          </div>
        </Dialog>}
      </article>)}</div>
      {open && (
        <Dialog
          title="Conectar Microsoft 365"
          onClose={() => setOpen(false)}
          busy={busy}
        >
          <p>
            O administrador registra o Pari no Microsoft Entra como aplicativo
            desktop público, com o endereço de retorno{" "}
            <code>http://localhost/callback</code>. Depois, a entrada acontece
            no navegador.
          </p>
          <label>
            Nome da conexão
            <input
              value={label}
              maxLength={80}
              onChange={(e) => setLabel(e.target.value)}
            />
          </label>
          <label>
            Serviço
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
            >
              <option value="onedrive">OneDrive</option>
              <option value="sharepoint">SharePoint Online</option>
            </select>
          </label>
          <label>
            ID do aplicativo do Pari
            <input
              value={clientId}
              onChange={(e) => setClientId(e.target.value.trim())}
              placeholder="ID público fornecido pelo administrador"
              autoComplete="off"
            />
          </label>
          <label>
            Organização Microsoft
            <input
              value={tenant}
              onChange={(e) => setTenant(e.target.value.trim())}
            />
          </label>
          <p className="muted">
            Use o ID da organização, organizations para contas de trabalho ou
            common para permitir também contas pessoais.
          </p>
          {provider === "sharepoint" && (
            <label>
              Endereço do site SharePoint
              <input
                value={site}
                onChange={(e) => setSite(e.target.value)}
                placeholder="https://suaorganizacao.sharepoint.com/sites/Contabilidade"
              />
            </label>
          )}
          <label>
            Uso da conexão
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="input">Entrada: consultar documentos</option>
              <option value="output">Saída: entregar pacotes revisados</option>
              <option value="both">Entrada e saída</option>
            </select>
          </label>
          <Notice>
            {provider === "sharepoint"
              ? "O administrador concede acesso ao site com Sites.Selected. A seleção de uma pasta não concede permissões no Microsoft 365."
              : "A Microsoft solicitará leitura dos arquivos; conexões de saída também solicitam escrita. O Pari restringe suas operações à pasta selecionada."}
          </Notice>
          <div className="form-actions">
            <Button
              variant="quiet"
              disabled={busy}
              onClick={() => setOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              disabled={
                busy ||
                !clientId ||
                !tenant ||
                !label.trim() ||
                (provider === "sharepoint" && !site)
              }
              onClick={async () => {
                const result = await run<{ id: string }>(
                  "microsoft365.create",
                  {
                    label,
                    client_id: clientId,
                    tenant_id: tenant,
                    provider,
                    access_mode: mode,
                    site_url: provider === "sharepoint" ? site : "",
                  },
                );
                if (result) {
                  setOpen(false);
                  await run(
                    "microsoft365.connect",
                    { id: result.id },
                    "Continue a autorização no navegador.",
                  );
                }
              }}
            >
              Salvar e entrar na Microsoft
            </Button>
          </div>
        </Dialog>
      )}
      {choosing && (
        <Dialog
          title="Escolher pasta Microsoft 365"
          onClose={() => setChoosing(null)}
          busy={busy}
        >
          <p>
            {current ? current.name : "Escolha uma biblioteca para navegar."}
          </p>
          <Notice>
            A pasta confirmada será o limite desta conexão. Pastas
            compartilhadas por atalho não são seguidas automaticamente.
          </Notice>
          {!!history.length && (
            <Button
              variant="quiet"
              disabled={busy}
              onClick={() => {
                const previous = history.at(-1);
                setHistory(history.slice(0, -1));
                if (previous) void browse(previous);
                else void roots(choosing);
              }}
            >
              Voltar
            </Button>
          )}
          {folders.map((folder) => (
            <div
              className="connector-toolbar"
              key={folder.drive_id + folder.id}
            >
              <span>{folder.name}</span>
              <Button
                variant="quiet"
                disabled={busy}
                onClick={() => {
                  setHistory([...history, current]);
                  void browse(folder);
                }}
              >
                Abrir {folder.name}
              </Button>
            </div>
          ))}
          {next && current && (
            <Button
              variant="quiet"
              disabled={busy}
              onClick={() => void browse(current, next)}
            >
              Mais pastas
            </Button>
          )}
          <div className="form-actions">
            <Button
              variant="quiet"
              disabled={busy}
              onClick={() => setChoosing(null)}
            >
              Cancelar
            </Button>
            <Button
              disabled={busy || !current}
              onClick={async () => {
                if (
                  current &&
                  (await run(
                    "microsoft365.bind",
                    {
                      id: choosing.id,
                      drive_id: current.drive_id,
                      folder_id: current.id,
                    },
                    "Pasta Microsoft 365 cadastrada.",
                  ))
                )
                  setChoosing(null);
              }}
            >
              Usar esta pasta
            </Button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
