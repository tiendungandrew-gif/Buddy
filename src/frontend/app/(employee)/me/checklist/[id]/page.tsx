import { TaskWorkflow } from "@/components/employee/task-workflow";

/** Mục việc nạp ở client từ `/me/checklist`: id trên URL là của người khác thì server không
 * trả mục đó, nên không cần kiểm quyền ở đây. */
export default async function TaskPage({ params }: PageProps<"/me/checklist/[id]">) {
  const { id } = await params;
  return <TaskWorkflow itemId={id} />;
}
