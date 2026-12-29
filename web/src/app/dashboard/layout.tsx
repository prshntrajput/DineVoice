import type { Metadata } from "next";
import { DashboardFrame } from "@/features/dashboard/DashboardFrame";

export const metadata: Metadata = { title: "Dashboard | DineVoice" };

export default function DashboardLayout({ children }: LayoutProps<"/dashboard">) {
  return <DashboardFrame>{children}</DashboardFrame>;
}
