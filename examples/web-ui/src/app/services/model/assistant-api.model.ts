// ---------------------------------------------------------------------------
// Request models
// ---------------------------------------------------------------------------

export interface RegisterRequest {
  user_email: string;
  name: string;
  last_name: string;
}

export interface TextMessageRequest {
  type: 'text';
  text: string;
  metadata?: Record<string, string>;
}

export interface ImageMessageRequest {
  type: 'image';
  uri: string;
  media_type: string;
}

export type CreateMessageRequest = TextMessageRequest | ImageMessageRequest;

// ---------------------------------------------------------------------------
// Response models
// ---------------------------------------------------------------------------

export interface TokenResponse {
  token: string;
  user_id: string;
  user_email: string;
  name: string;
  last_name: string;
}

export interface PaginationMeta {
  total: number;
  limit: number;
  offset: number;
  hasMore: boolean;
}

// -- Conversations ----------------------------------------------------------

export interface ConversationSummary {
  session_id: string;
  session_title: string;
  agent_id: string;
  user_email: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationListResponse {
  data: ConversationSummary[];
  pagination: PaginationMeta;
}

// -- Messages ---------------------------------------------------------------

export interface MessageEvent {
  type: string;
  content: Record<string, unknown>;
}

export interface MessageSummary {
  message_id: string;
  session_id: string;
  role: 'user' | 'assistant' | 'tool';
  content: string;
  events?: MessageEvent[];
  created_at: string;
}

export interface MessageListResponse {
  data: MessageSummary[];
  pagination: PaginationMeta;
}

// -- Evaluations ------------------------------------------------------------

export interface EvaluationSummary {
  id: string;
  user_id: string;
  workshop_id: string;
  challenge_id: string;
  submitted_prompt: string;
  obtained_score: number;
  assistant_feedback: Record<string, unknown>;
  name: string;
  last_name: string;
  user_email: string;
  created_at: string;
}

export interface EvaluationListResponse {
  data: EvaluationSummary[];
  pagination: PaginationMeta;
}

export interface ChallengeScore {
  score: number;
  submitted_prompt: string;
}

export interface RankingUserRow {
  user_email: string;
  total_score: number;
  challenges: Record<string, ChallengeScore>;
}

export interface RankedWorkshops {
  workshop_id: string;
  title: string;
  tags: string[];
}

export interface RankingResponse {
  workshop_id: string;
  challenge_ids: string[];
  rows: RankingUserRow[];
}

// ---------------------------------------------------------------------------
// SSE event models (discriminated union)
// ---------------------------------------------------------------------------

export interface SseConversationCreatedEvent {
  type: 'conversation_created';
  content: {
    conversation_id: string;
    title?: string;
    created_at: string;
  };
}

export interface SseTitleGeneratedEvent {
  type: 'title_generated';
  content: {
    conversation_id: string;
    title: string;
  };
}

export interface SseTextEvent {
  type: 'text';
  content: { text: string };
}

export interface SseReasoningEvent {
  type: 'reasoning';
  content: { text: string };
}

export interface SseToolCallEvent {
  type: 'tool_call';
  content: {
    call_id: string;
    tool_type: string;
    name: string;
  };
}
//


export interface SseToolResultEvent {
  type: 'tool_result';
  content: {
    call_id: string;
    tool_type: string;
    name: string;
    result: string;
    error: string | null;
    result_widget: string;
  };
}

export interface SseStreamEndEvent {
  type: 'stream_end';
  content: {
    session_id: string;
    usage?: {
      input_tokens: number;
      output_tokens: number;
      total_tokens: number;
    };
  };
}

export interface SseErrorEvent {
  type: 'error';
  content: {
    message: string;
    code: string;
  };
  session_id?: string;
}

export type SseEvent =
  | SseConversationCreatedEvent
  | SseTitleGeneratedEvent
  | SseTextEvent
  | SseReasoningEvent
  | SseToolCallEvent
  | SseToolResultEvent
  | SseStreamEndEvent
  | SseErrorEvent;
