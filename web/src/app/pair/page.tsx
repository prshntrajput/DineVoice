import type { Metadata } from "next";
import { PairForm } from "@/features/tablet/PairForm";

export const metadata: Metadata = { title: "Connect this tablet | DineVoice" };

export default function PairPage() {
  return <PairForm />;
}
