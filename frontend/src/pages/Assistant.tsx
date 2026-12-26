import { FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import { Async, Card, ErrorBox, Notice, PageHeader, Spinner } from "../components/ui";

interface Status { enabled: boolean; configured: boolean; model: string; privacy: string }
interface Msg { role: "user" | "assistant"; content: string; tools?: string[] }

const EXAMPLES = [
  "¿Cuánto ha crecido mi patrimonio este año y por qué?",
  "¿Qué ganancias patrimoniales llevo realizadas este año y cuánto pagaría?",
  "¿Tengo que presentar el modelo 720?",
  "¿Qué vencimientos y cuotas tengo en los próximos tres meses?",
  "¿En qué gasto más cada mes?",
];

export default function Assistant() {
  const t = useT();
  const { user } = useAuth();
  const status = useApi<Status>("/assistant/status");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => end.current?.scrollIntoView({ behavior: "smooth" }), [msgs]);

  const send = async (text: string) => {
    if (!text.trim()) return;
    const next: Msg[] = [...msgs, { role: "user", content: text.trim() }];
    setMsgs(next);
    setInput("");
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post<{ answer: string; tools_used: string[] }>("/assistant/chat", { messages: next.map(({ role, content }) => ({ role, content })) });
      setMsgs([...next, { role: "assistant", content: r.answer, tools: r.tools_used }]);
    } catch (e) {
      setErr((e as Error).message);
      setMsgs(msgs);
      setInput(text);
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void send(input); };
  const consent = async (enabled: boolean) => {
    setErr(null);
    try { status.setData(await api.put<Status>("/assistant/consent", { enabled })); } catch (e) { setErr((e as Error).message); }
  };

  return (
    <>
      <PageHeader title={t("Asistente")} sub="Pregunta en lenguaje natural sobre tu patrimonio. Solo lee tus datos; nunca modifica nada." />
      <ErrorBox error={err} />
      <Async state={status}>
        {(s) => (
          <>
            {!s.configured && <Notice kind="info">El servidor no tiene credenciales de la API de Anthropic. El administrador puede ejecutar <code>ant auth login</code> en el servidor o definir <code>ANTHROPIC_API_KEY</code> en <code>.env</code>.</Notice>}
            {!s.enabled ? (
              <Card title="Activar el asistente">
                <p>{s.privacy}</p>
                <p className="small muted">Modelo: {s.model}.</p>
                {user?.role === "owner" ? <button className="primary" onClick={() => consent(true)}>Acepto y activo el asistente</button> : <Notice>Pide al titular del hogar que lo active en esta página.</Notice>}
              </Card>
            ) : (
              <Card title="Conversación" tools={<>
                <button className="small" onClick={() => setMsgs([])} disabled={!msgs.length}>Nueva conversación</button>
                {user?.role === "owner" && <button className="small danger" onClick={() => consent(false)}>Desactivar</button>}
              </>}>
                <div className="chat" style={{ minHeight: 240, maxHeight: "60vh", overflowY: "auto", marginBottom: 12 }}>
                  {!msgs.length && (
                    <div className="stack">
                      <p className="muted">Ejemplos:</p>
                      <div className="row">{EXAMPLES.map((x) => <button key={x} className="small" onClick={() => send(x)}>{x}</button>)}</div>
                    </div>
                  )}
                  {msgs.map((m, i) => (
                    <div key={i} className={`msg ${m.role}`}>
                      <span className={m.role === "assistant" ? "money" : undefined}>{m.content}</span>
                      {m.tools && m.tools.length > 0 && <div className="small muted" style={{ marginTop: 6 }}>Datos consultados: {m.tools.join(", ")}</div>}
                    </div>
                  ))}
                  {busy && <div className="msg assistant"><Spinner /> Pensando…</div>}
                  <div ref={end} />
                </div>
                <form className="row" onSubmit={submit} style={{ flexWrap: "nowrap" }}>
                  <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Escribe tu pregunta…" disabled={busy} aria-label="Pregunta" />
                  <button className="primary" disabled={busy || !input.trim()}>Enviar</button>
                </form>
                <p className="small muted" style={{ marginTop: 8 }}>Las respuestas pueden contener errores: comprueba las cifras en las páginas correspondientes (p. ej. <Link to="/tax">Fiscalidad</Link>). No es asesoramiento financiero ni fiscal.</p>
              </Card>
            )}
          </>
        )}
      </Async>
    </>
  );
}
