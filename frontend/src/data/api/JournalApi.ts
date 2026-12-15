import type {
  CancelBody,
  CloseBody,
  CorrectionBody,
  CreateBody,
  Digest,
  GroupBy,
  NoteBody,
  OpenBody,
  Operation,
  OperationFilters,
  OperationList,
  StatsResponse,
  WriteResult,
} from '@/domain/journal';
import { ApiError } from './ApiProvider';

export interface FieldIssue {
  field: string;
  message: string;
}

/** Erro do Diário: carrega o código estável da API (`code`) e os detalhes por campo. */
export class JournalApiError extends ApiError {
  constructor(
    message: string,
    status: number | undefined,
    readonly code: string,
    readonly details: FieldIssue[] = [],
  ) {
    super(message, status);
    this.name = 'JournalApiError';
  }
}

type Fetch = typeof fetch;
type Query = Record<string, string | number | undefined | null>;

export interface StatsQuery extends Omit<OperationFilters, 'limit' | 'offset' | 'sort'> {
  groupBy?: GroupBy | '';
  asOf?: string;
}

function qs(q: Query): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) {
    if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : '';
}

/**
 * Cliente da API do Diário. Apenas transporta dados: nenhuma regra de negócio, estado ou cálculo
 * é feito aqui. Só há GET e POST — a API não expõe edição nem exclusão.
 */
export class JournalApi {
  constructor(
    private readonly baseUrl = '',
    private readonly fetchImpl: Fetch = (...a) => fetch(...a),
  ) {}

  private async request<T>(
    method: 'GET' | 'POST',
    path: string,
    body?: unknown,
    idempotencyKey?: string,
  ): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
    let res: Response;
    try {
      res = await this.fetchImpl(`${this.baseUrl}/api/v1/journal${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new JournalApiError(
        'Backend indisponível. Verifique se a API está em execução.',
        undefined,
        'NETWORK',
      );
    }
    let payload: unknown = null;
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
    if (!res.ok) {
      const env = (
        payload as { error?: { code?: string; message?: string; details?: FieldIssue[] } }
      )?.error;
      throw new JournalApiError(
        env?.message ?? `Falha na API (${res.status})`,
        res.status,
        env?.code ?? 'HTTP_ERROR',
        env?.details ?? [],
      );
    }
    return payload as T;
  }

  listOperations(f: OperationFilters = {}) {
    return this.request<OperationList>('GET', `/operations${qs({ ...f })}`);
  }
  getOperation(id: string) {
    return this.request<Operation>('GET', `/operations/${encodeURIComponent(id)}`);
  }
  stats(q: StatsQuery = {}) {
    return this.request<StatsResponse>('GET', `/stats${qs({ ...q })}`);
  }
  weeklyDigest(week?: string, symbol?: string) {
    return this.request<Digest>('GET', `/digest/weekly${qs({ week, symbol })}`);
  }

  create(body: CreateBody, key?: string) {
    return this.request<WriteResult>('POST', '/operations', body, key);
  }
  open(id: string, body: OpenBody, key?: string) {
    return this.write(id, 'open', body, key);
  }
  close(id: string, body: CloseBody, key?: string) {
    return this.write(id, 'close', body, key);
  }
  cancel(id: string, body: CancelBody, key?: string) {
    return this.write(id, 'cancel', body, key);
  }
  correct(id: string, body: CorrectionBody, key?: string) {
    return this.write(id, 'corrections', body, key);
  }
  note(id: string, body: NoteBody, key?: string) {
    return this.write(id, 'notes', body, key);
  }
  private write(id: string, action: string, body: unknown, key?: string) {
    return this.request<WriteResult>(
      'POST',
      `/operations/${encodeURIComponent(id)}/${action}`,
      body,
      key,
    );
  }
}
