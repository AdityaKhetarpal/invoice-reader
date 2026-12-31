# Invoice Reader

**Reads scanned receipts and invoices, checks that the sums add up, and sends the doubtful ones to a person.**

**Live site:** https://invoice-reader-ak.vercel.app

[![CI](https://github.com/AdityaKhetarpal/invoice-reader/actions/workflows/ci.yml/badge.svg)](https://github.com/AdityaKhetarpal/invoice-reader/actions/workflows/ci.yml)

## Results

308 test pages, marked once. Malaysian test receipts come from shops that were not in the training set.

<!-- results -->
| Test set | Pages | Fields read correctly | Pages fully right | No human check needed | Of those, with a mistake |
|---|---:|---:|---:|---:|---:|
| Malaysian receipts | 158 | **88.9%** | 93 | **23** (14.6%) | 2 |
| Indonesian receipts | 100 | **87.2%** | 69 | **61** (61.0%) | 1 |
| Indian GST invoices (synthetic) | 50 | **99.5%** | 47 | **36** (72%) | 0 |
<!-- /results -->

A page is right only if every field is right. Amounts, dates and numbers must match exactly. Names and addresses need 90%
of their characters to match, because the published answers contain typing mistakes. The full marks are in
[results/results.json](results/results.json) and every page's reading is in
[results/results_pages.json](results/results_pages.json).

### Against an open vision model

| Fields read correctly | Simple rules | Qwen3-VL-4B | This reader |
|---|---:|---:|---:|
| Malaysian receipts | 70.7% | **93.0%** | 88.9% |
| Indonesian receipts | 65.9% | 79.7% | **87.2%** |
| Indian GST invoices (synthetic) | 81.9% | 93.0% | **99.5%** |

Qwen3-VL-4B (4-bit, through llama.cpp) saw the picture and got instructions, with no training here. It is the better reader on
Malaysian receipts, mostly because it finds the total: 147 of 158 against 108. This reader does better on the other two sets,
partly because it was trained on their formats. Of the vision model's 101 mistakes on Indonesian receipts, 56 are values it
filled in where the published answer has none, such as a subtotal on a bill without one. It also got 21 of the 100 GST
numbers wrong. Both receipt sets are public, so it may have seen some of these pages before. It took about 73 seconds a page
on GitHub's free machines. Its answers are in [results/vision_4B](results/vision_4B).

## How it works

1. **Find the text.** PP-OCR (a small open vision model, through RapidOCR) finds each piece of text and its position.
2. **Decide what each number means.** A linear model reads the words near a number, and boosted trees add its column, place
   and size. The output is a label: item price, tax, subtotal, total, cash, change and so on.
3. **Do the sums.** [checks.py](invoicereader/checks.py) is plain arithmetic: items against the subtotal, subtotal plus tax
   against the total, cash less change, quantity times rate. GST invoices also get their two GST numbers and the kind of GST checked.
4. **Let it through, or ask.** [route.py](invoicereader/route.py) sends a page to a person if any sum fails, or if the
   estimated chance that every field is right is below a cut-off. The cut-off comes from pages the reader was not trained on
   and that are not in the test set, aiming for at most 5% wrong among the pages let through.

## What I learned

- **Sums can label training data.** The Malaysian set says only what the total is. When cash less change equals the known
  total and the price column adds up to it, the meaning of every other number is settled too. That turned 224 of the 324 training
  receipts into fully labelled ones ([weak.py](invoicereader/weak.py)).
- **Sums can also fix a reading.** If the first reading does not add up, the reader tries the model's next best guesses and
  keeps them only if the sums then work. It only ever uses numbers printed on the page.
- **One supplier can sink the average.** 46 of the 158 Malaysian test pages are delivery invoices from one bakery. They print
  “Total 0% supplies”, “Total 6% supplies” and “Total Payable”, and the reader got the final total right on 1 of the 46. On the
  other 112 pages it got 107. All 46 bakery pages were sent to a person.
- **A few corrections were not enough.** Adding five corrected bakery pages to the training set moved the remaining 41 from
  2 fully right to 4 ([results/corrections.json](results/corrections.json)). Simple rules beat the trained reader on this layout.
- **Of the 3 mistakes that got through, one was a misreading** (2018 read as 2020). In the other two the reader matches the
  page and the published answer looks wrong. They are still counted as mistakes.

- **The obvious next step is to use both.** The vision model finds totals this reader misses, and the sums could check
  either one. That has not been built or tested.

## Limits

- The GST invoices are **synthetic**: 50 invented pages, 10 with a planted sum mistake, 20 in layouts kept out of training.
  They are cleaner than real scans. Real Indian invoices have not been tested.
- Sums cannot check a name or a date.
- Pages with several receipts, handwriting and upside-down photos are not handled.

## Run it

```bash
pip install -e .
invoice-reader my-receipt.jpg another.png --out results.json
```

Or with Docker:

```bash
docker build -t invoice-reader .
docker run --rm -v "$PWD/scans:/scans" invoice-reader /scans/my-receipt.jpg
```

`models/reader.pkl` is a Python pickle, so only load a copy you trust.

## Train and test again

```bash
pip install -e ".[dev]"
git clone --depth 1 https://github.com/zzzDavid/ICDAR-2019-SROIE sroie
python scripts/get_cord.py data/cord
python scripts/make_gst_invoices.py data/gst_train --n 180 --seed 11 --layouts train
python scripts/ocr_folder.py sroie/data/img data/sroie_ocr
python scripts/ocr_folder.py data/cord/img data/cord/ocr
python scripts/ocr_folder.py data/gst_train/img data/gst_train/ocr
python scripts/train_and_test.py --sroie sroie/data --sroie-ocr data/sroie_ocr --cord data/cord --gst-train data/gst_train
python scripts/build_site.py
```

Add `--dev` to mark the validation pages while changing things, and leave the test pages for the end.

## Data

| Set | Pages used | Source |
|---|---:|---|
| Malaysian receipts | 623 | [SROIE (ICDAR 2019)](https://github.com/zzzDavid/ICDAR-2019-SROIE), corrected copy. Pictures are not included here. |
| Indonesian receipts | 1,000 | [CORD v2](https://github.com/clovaai/cord) by NAVER Clova, CC BY 4.0. Five resized pictures are used on the site. |
| Indian GST invoices | 290 | Synthetic, made by [make_gst_invoices.py](scripts/make_gst_invoices.py). |

The code is under the MIT licence. Fonts on the site are Archivo and Public Sans, both under the SIL Open Font License.
