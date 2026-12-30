/** What the customer sees in each step. The words are here, the decisions in RecordingScreen. */

import { useEffect, useRef, useState } from "react";
import { Plate } from "./Plate";
import { MAX_SECONDS, type Recorder, type Recording } from "./recorder";
import { BigButton, Both, Headline } from "./words";

export function Start({ onTap }: { onTap: () => void }) {
  return (
    <>
      <div className="space-y-5">
        <Headline words={{ hi: "आज का खाना कैसा लगा?", en: "How was your food today?" }} />
        <Both
          words={{ hi: "प्लेट को छूकर बोलिए", en: "Tap the plate and speak" }}
          className="text-2xl"
        />
      </div>
      <div className="justify-self-center">
        <Plate label="Tap and speak" icon="speak" onTap={onTap} />
      </div>
    </>
  );
}

type NoticeProps = {
  restaurant: string;
  opening: boolean;
  onAgree: () => void;
  onRefuse: () => void;
};

export function Notice({ restaurant, opening, onAgree, onRefuse }: NoticeProps) {
  const agree = { hi: "ठीक है, शुरू करें", en: "I agree, start" };
  const wait = { hi: "माइक खुल रहा है…", en: "Opening the microphone…" };
  const rules = [
    {
      hi: `हम आपकी आवाज़ रिकॉर्ड करेंगे, ताकि ${restaurant} जान सके कि क्या अच्छा था और क्या नहीं।`,
      en: `We record your voice, so ${restaurant} knows what was good and what was not.`,
    },
    {
      hi: "एक AI सेवा उसे लिखकर रखती है। रिकॉर्डिंग 30 दिन बाद मिट जाती है।",
      en: "An AI service writes it down. The recording is deleted after 30 days.",
    },
    {
      hi: "अपना नाम या फ़ोन नंबर मत बताइए। कुछ मिटवाना हो, तो स्टाफ़ से कहिए।",
      en: "Please don't say your name or phone number. To have it deleted, ask the staff.",
    },
  ];
  return (
    <div className="max-w-[46rem] space-y-6 sm:space-y-8 landscape:col-span-2">
      <Headline words={{ hi: "बोलने से पहले", en: "Before you speak" }} />
      <ul className="space-y-4 text-base leading-snug sm:space-y-5 sm:text-xl">
        {rules.map((rule) => (
          <li key={rule.en}>
            <Both words={rule} className="space-y-1" />
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-3 sm:gap-4">
        <BigButton words={opening ? wait : agree} onTap={onAgree} busy={opening} main />
        <BigButton words={{ hi: "रहने दें", en: "No, thanks" }} onTap={onRefuse} />
      </div>
    </div>
  );
}

export function RecordingNow({ recorder }: { recorder: Recorder }) {
  const [seconds, setSeconds] = useState(0);
  const food = useRef<SVGGElement>(null);

  useEffect(() => {
    let frame = 0;
    const draw = () => {
      const bowls = food.current?.querySelectorAll<SVGCircleElement>("[data-food]") ?? [];
      recorder.loudness().forEach((loud, bowl) => {
        bowls[bowl]?.setAttribute("r", String(14 + loud * 26));
      });
      setSeconds(Math.floor((performance.now() - recorder.startedAt) / 1000));
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [recorder]);

  return (
    <>
      <div className="space-y-5">
        <Headline words={{ hi: "बोलिए, हम सुन रहे हैं", en: "Speak, we are listening" }} />
        <Both
          words={{ hi: "रोकने के लिए प्लेट छुएँ", en: "Tap the plate to stop" }}
          className="text-2xl"
        />
        <p role="timer" className="text-5xl font-bold tabular-nums">
          {asClock(MAX_SECONDS - seconds)}
        </p>
      </div>
      <div className="justify-self-center">
        <Plate
          label="Stop recording"
          icon="stop"
          filled={seconds / MAX_SECONDS}
          foodRef={food}
          onTap={recorder.stop}
        />
      </div>
    </>
  );
}

type CheckProps = { recording: Recording; onSend: () => void; onAgain: () => void };

export function Check({ recording, onSend, onAgain }: CheckProps) {
  const player = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [heard, setHeard] = useState(0);

  useEffect(() => {
    const audio = player.current;
    const url = URL.createObjectURL(recording.audio);
    if (audio) audio.src = url;
    return () => {
      audio?.pause();
      URL.revokeObjectURL(url);
    };
  }, [recording]);

  function playOrPause() {
    if (playing) player.current?.pause();
    else void player.current?.play();
  }

  return (
    <>
      <div className="space-y-8">
        <Headline words={{ hi: "एक बार सुन लीजिए", en: "Listen before you send" }} />
        <div className="flex flex-wrap gap-4">
          <BigButton words={{ hi: "भेजें", en: "Send" }} onTap={onSend} main />
          <BigButton words={{ hi: "फिर से बोलें", en: "Record again" }} onTap={onAgain} />
        </div>
      </div>
      <div className="justify-self-center">
        <Plate
          label={playing ? "Pause" : "Play"}
          icon={playing ? "pause" : "play"}
          filled={Math.min(1, heard / recording.seconds)}
          onTap={playOrPause}
        />
        <audio
          ref={player}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setHeard(0)}
          onTimeUpdate={(event) => setHeard(event.currentTarget.currentTime)}
        />
      </div>
    </>
  );
}

export function Done() {
  return (
    <>
      <div className="space-y-5" role="status">
        <Headline words={{ hi: "धन्यवाद!", en: "Thank you!" }} />
        <Both
          words={{
            hi: "आपकी बात रेस्टोरेंट तक पहुँच जाएगी।",
            en: "The restaurant will get your feedback.",
          }}
          className="text-2xl"
        />
      </div>
      <div className="justify-self-center">
        <Plate label="" icon="none" empty />
      </div>
    </>
  );
}

const PROBLEMS = {
  blocked: {
    title: { hi: "माइक बंद है", en: "The microphone is blocked" },
    help: {
      hi: "स्टाफ़ को बुलाइए। ब्राउज़र की सेटिंग में इस साइट के लिए माइक चालू करना होगा।",
      en: "Please call the staff. Allow the microphone for this site in the browser settings.",
    },
  },
  no_microphone: {
    title: { hi: "माइक नहीं मिला", en: "We can't find a microphone" },
    help: {
      hi: "स्टाफ़ को बुलाइए। शायद कोई दूसरा ऐप माइक इस्तेमाल कर रहा है।",
      en: "Please call the staff. Maybe another app is using the microphone.",
    },
  },
  too_short: {
    title: { hi: "कुछ सुनाई नहीं दिया", en: "That was too short" },
    help: {
      hi: "फिर से कोशिश कीजिए। बोलने के बाद ही प्लेट छुएँ।",
      en: "Try again, and tap the plate only when you have finished.",
    },
  },
  not_saved: {
    title: { hi: "यह सेव नहीं हुआ", en: "We could not save it" },
    help: {
      hi: "टैबलेट में जगह नहीं है। स्टाफ़ को बताइए।",
      en: "The tablet has no space left. Please tell the staff.",
    },
  },
};

export type ProblemKind = keyof typeof PROBLEMS;

type ProblemProps = { kind: ProblemKind; onRetry: () => void; onBack: () => void };

export function Problem({ kind, onRetry, onBack }: ProblemProps) {
  const { title, help } = PROBLEMS[kind];
  return (
    <div role="alert" className="max-w-[46rem] space-y-8 landscape:col-span-2">
      <Headline words={title} />
      <Both words={help} className="space-y-1 text-2xl leading-snug" />
      <div className="flex flex-wrap gap-4">
        <BigButton words={{ hi: "फिर से कोशिश करें", en: "Try again" }} onTap={onRetry} main />
        <BigButton words={{ hi: "रहने दें", en: "Cancel" }} onTap={onBack} />
      </div>
    </div>
  );
}

function asClock(seconds: number): string {
  const left = Math.max(0, seconds);
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
}
