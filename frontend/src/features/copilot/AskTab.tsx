import { useState, type FormEvent } from "react";

import { extractErrorMessage } from "@/api/client";
import { useAskCopilot } from "@/api/copilot";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Label } from "@/components/ui/Label";
import { Textarea } from "@/components/ui/Textarea";

import { CitationList } from "./CitationList";

const MIN_QUESTION_LENGTH = 3;
const QUESTION_LIMIT = 1000;

/** Ask about the uploaded contracts and policies. An answer is shown with its sources, or as "not found". */
export function AskTab() {
  const ask = useAskCopilot();
  const [question, setQuestion] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = question.trim();
    if (trimmed.length < MIN_QUESTION_LENGTH) {
      setError("Type a question first.");
      return;
    }
    setError(null);
    ask.mutate(trimmed, { onError: (failure) => setError(extractErrorMessage(failure)) });
  };

  const answer = ask.data;

  return (
    <div className="space-y-4">
      <Card padding="md">
        <form onSubmit={submit} className="space-y-3">
          <div>
            <Label htmlFor="copilot-question">Your question</Label>
            <Textarea
              id="copilot-question"
              rows={3}
              maxLength={QUESTION_LIMIT}
              placeholder="For example: What are the payment terms in the Acme contract?"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger-fg">
              {error}
            </p>
          )}
          <Button type="submit" loading={ask.isPending}>
            {ask.isPending ? "Looking…" : "Ask"}
          </Button>
        </form>
      </Card>

      <div aria-live="polite">
        {answer && !ask.isPending && (
          <Card padding="md" className="space-y-4">
            <section aria-label="Answer" className="space-y-2">
              <h2 className="text-base font-semibold text-text-primary">
                {answer.grounded ? "Answer" : "Not found in your documents"}
              </h2>
              <p className="whitespace-pre-wrap break-words text-sm text-text-primary">{answer.answer}</p>
            </section>
            <CitationList citations={answer.citations} />
          </Card>
        )}
      </div>
    </div>
  );
}
