import { FeedbackDetail } from "@/features/feedback/FeedbackDetail";

export default async function FeedbackDetailPage({
  params,
}: PageProps<"/dashboard/feedback/[id]">) {
  const { id } = await params;
  return <FeedbackDetail id={id} />;
}
