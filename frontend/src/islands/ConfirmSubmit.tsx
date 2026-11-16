import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";

type Props = {
  form: string;            // id of the server-rendered POST form to submit on confirm
  label: string;           // trigger text
  title: string;
  description: string;
  confirm: string;         // confirm button text, same verb as the trigger
  cancel?: string;
  size?: "sm" | "default";
};

/* A shadcn/ui AlertDialog that guards a destructive server form. Nothing happens on the
   server until the confirm button calls requestSubmit() on the real <form>. Focus returns
   to the trigger when the dialog is cancelled (Radix handles that). */
export function ConfirmSubmit({ form, label, title, description, confirm, cancel = "Keep it", size = "sm" }: Props) {
  const submit = () => {
    const el = document.getElementById(form);
    if (el instanceof HTMLFormElement) el.requestSubmit();
  };
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button type="button" variant="outline" size={size} className="border-ink text-ink hover:bg-paper-deep">
          {label}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent className="border-ink">
        <AlertDialogHeader>
          <AlertDialogTitle className="font-serif text-xl font-normal">{title}</AlertDialogTitle>
          <AlertDialogDescription className="text-[15px] text-ink">{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="border-ink text-ink hover:bg-paper-deep">{cancel}</AlertDialogCancel>
          <AlertDialogAction onClick={submit} className="bg-rust text-white hover:bg-rust-deep">
            {confirm}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
