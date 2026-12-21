"""Entrada da engine para conectores que já retornam os modelos do SDK."""
from dataclasses import asdict
import json
from pari_models.accounting import AccountingEntry, AccountingAccount, BankTransaction, Company, ModelError
from .extraction import fact


def from_canonical(company:Company, records, *, bank_account_map=None):
    """Não executa conectores. Contas bancárias contábeis exigem mapa revisado explícito."""
    mapping=bank_account_map or {}
    if not company.fiscal_identity.verified or company.fiscal_identity.scheme!='CNPJ':
        raise ModelError('Empresa exige identidade fiscal confirmada.')
    result=[]
    for record in records:
        if (record.organization_id,record.company_id)!=(company.organization_id,company.id):
            raise ModelError('Registro canônico pertence a outra empresa.')
        if isinstance(record,AccountingAccount):
            raw={'kind':'chart','external_id':record.id,'accounts':[{'id':record.id,'active':record.active,'bank_account':mapping.get(record.id)}]}
        elif isinstance(record,AccountingEntry):
            accounts={mapping[c.account_id] for c in record.components if c.account_id in mapping}
            raw={'kind':'entry','external_id':record.id,'date':record.posting_date.isoformat(),'period':record.accrual_period,
                'bank_account':next(iter(accounts)) if len(accounts)==1 else None,
                'reference':record.bank_transaction_ids[0] if len(record.bank_transaction_ids)==1 else None,
                'existing_entry_id':record.existing_entry_id or record.id,
                'components':[{'account_id':c.account_id,'side':c.side.value,'amount_minor':c.amount.minor_units,
                    'currency':c.amount.currency,'evidence_ids':list(c.evidence_ids)} for c in record.components]}
        elif isinstance(record,BankTransaction):
            raw={'kind':'bank','external_id':record.occurrence_id,'date':record.booked_on.isoformat(),
                'bank_account':record.bank_account_id,'reference':record.id,'amount_minor':record.amount.minor_units,
                'currency':record.amount.currency,'description':record.description}
        else:raise ModelError('Este modelo não possui parser contábil nesta versão.')
        origin=record.provenance[0]
        converted=fact(raw,tax_id=company.fiscal_identity.value,document_id=origin.source_document_id,
            sha256=origin.sha256,source_id=origin.instance_id,locator=origin.locator)
        converted['provenance']=[asdict(p) for p in record.provenance]
        result.append(converted)
    return result
