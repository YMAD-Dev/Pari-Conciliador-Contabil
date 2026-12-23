import { useEffect, useId, useRef, type ReactNode, type ComponentProps } from 'react';
import { X, LoaderCircle, CircleCheck, CircleAlert, Info } from 'lucide-react';

export function Form({className='',...props}:ComponentProps<'form'>){
  return <form {...props} className={`pari-form ${className}`} />;
}

export function Button({ children, onClick, type = 'button', variant = 'primary', disabled = false, className = '' }: {
  children: ReactNode; onClick?: () => void; type?: 'button' | 'submit'; variant?: 'primary' | 'secondary' | 'quiet' | 'danger'; disabled?: boolean; className?: string;
}) {
  return <button type={type} onClick={onClick} className={`button ${variant} ${className}`} disabled={disabled}>{children}</button>;
}

export function Busy({ children = 'Salvando…' }: { children?: ReactNode }) {
  return <><LoaderCircle size={16} className="spinner" aria-hidden="true" />{children}</>;
}

export function Dialog({ title, children, onClose, busy = false, wide = false, error = '', drawer = false }: {
  title: string; children: ReactNode; onClose: () => void; busy?: boolean; wide?: boolean; error?: string; drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const headingId = useId();
  useEffect(() => {
    const element = ref.current;
    element?.showModal();
    return () => { element?.close(); };
  }, []);
  return <dialog ref={ref} className={`dialog ${wide ? 'wide' : ''} ${drawer ? 'integration-drawer' : ''}`} aria-labelledby={headingId}
    onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}>
    <div className="dialog-heading"><h2 id={headingId}>{title}</h2><button className="icon-button" aria-label="Fechar janela" disabled={busy} onClick={onClose}><X size={20} /></button></div>
    {error && <p className="field-error" role="alert">{error}</p>}
    <div className="pari-form dialog-body">{children}</div>
  </dialog>;
}

export function Notice({ children, kind = 'info' }: { children: ReactNode; kind?: 'info' | 'success' | 'warning' }) {
  const Icon = kind === 'success' ? CircleCheck : kind === 'warning' ? CircleAlert : Info;
  return <div className={`notice ${kind}`}><Icon size={18} aria-hidden="true" /><div>{children}</div></div>;
}

export function EmptyState({ icon, title, children, actions }: { icon: ReactNode; title: string; children: ReactNode; actions?: ReactNode }) {
  return <div className="empty-state"><div className="empty-icon">{icon}</div><h2>{title}</h2><p>{children}</p>{actions && <div className="button-row">{actions}</div>}</div>;
}
