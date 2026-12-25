import { useEffect, useState } from 'react';
import type { JobProgressEvent } from './types';

export function useJobStream(
  jobId: string | null,
  onDone?: (event: JobProgressEvent) => void,
  onFailed?: (event: JobProgressEvent) => void
) {
  const [event, setEvent] = useState<JobProgressEvent | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    if (!jobId) return;
    setRunning(true);
    const es = new EventSource(`/api/jobs/${jobId}/events`);
    es.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as JobProgressEvent;
        setEvent(parsed);
        if (parsed.event === 'done') {
          setRunning(false);
          es.close();
          onDone?.(parsed);
        } else if (parsed.event === 'failed') {
          setRunning(false);
          es.close();
          onFailed?.(parsed);
        }
      } catch {
        // ignore keepalive / malformed chunk
      }
    };
    es.onerror = () => {
      setRunning(false);
      es.close();
    };
    return () => {
      es.close();
    };
  }, [jobId]);

  return { event, running };
}
