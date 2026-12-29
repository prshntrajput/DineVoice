import { Report } from "@/features/reports/Report";

export default async function ReportPage({ params }: PageProps<"/dashboard/reports/[id]">) {
  const { id } = await params;
  return <Report id={id} />;
}
