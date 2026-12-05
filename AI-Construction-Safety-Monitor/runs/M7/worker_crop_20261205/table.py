"""Print the headline tables from eval_<split>.json (read-only)."""
import json, sys
for split in sys.argv[1:]:
    s = json.load(open(f"eval_{split}.json", encoding="utf-8"))["summary"]
    print(f"\n===== {split}: images {s['images']}, GT boxes {s['gt_boxes']}, people {s['people']}, images without people {s['images_without_people']}, "
          f"GT inside a detected person (10% pad) {s['gt_boxes_inside_a_detected_person_10pct']}, consistency {s['consistency']}")
    print("method | class: P / R / F1 / AP50 / AP50-95 / FP / FN")
    for m, d in s["detection"].items():
        print(m, " | ".join(f"{c}: {v['precision']:.3f}/{v['recall']:.3f}/{v['f1']:.3f}/{v['AP50']:.3f}/{v['AP50_95']:.3f}/{v['fp']}/{v['fn']}" for c, v in d.items() if c != "mean"),
              "| MEAN", "/".join(f"{d['mean'][k]:.3f}" for k in ("precision", "recall", "f1", "AP50", "AP50_95")))
    print("worker items (per worker x helmet/vest) vs derived GT: bin -> decided/unknown | correct/wrong of items with GT (rate) | missing found / gt missing | false missing")
    for m, d in s["worker"].items():
        print(m)
        for b, c in d.items():
            print(f"   {b:7s} workers {c['workers']:4d} items {c['items']:5d} decided {c['decided']:4d} unknown {c['unknown']:4d} | withGT {c['items_with_gt']:4d} correct {c['correct']:4d} ({c['correct_rate']}) wrong {c['wrong']:3d} ({c['wrong_rate']}) acc|decided {c['accuracy_when_decided']} | missing {c['missing_found']}/{c['gt_missing']} | false-missing {c['false_missing']} | decided w/o GT {c['decided_no_gt']}")
    print("time s/img", s["time_s_mean"], "calls", s["model_calls_total"])
