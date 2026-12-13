;;; ===================================================================
;;;  CommonCut.lsp  -  common-line cutting for plasma, inside AutoCAD
;;;
;;;  CG     a block of parts in rows and columns: rows are lined up on the
;;;         left, each row is pulled together, then the rows are pulled
;;;         together. Each line stops 10 mm short of the outline and of the
;;;         lines it meets, so no two cut lines intersect.
;;;  CJ     joint: connect two or more shapes into ONE contour with a neck
;;;         of chosen width in the middle of the facing edges (straight and
;;;         parallel, at any angle). Shapes stay
;;;         where they are, no common line. Chain: each shape is joined to
;;;         the nearest facing one.
;;;  CJW    set the joint width.
;;;  CCSET  set kerf, trim, and bridges (a 10 mm uncut gap in common lines
;;;         over 1000 mm: 1 gap above 1000, 2 from 2000 ...).
;;;
;;;  Run CC again on the result and the next part to add more parts.
;;;  Ctrl+Z undoes one run completely.
;;;  Shapes must be closed LWPOLYLINEs (use JOIN or PEDIT first if they
;;;  are loose lines; CONVERTPOLY for old 2D polylines). The facing edges
;;;  must be straight.
;;; ===================================================================
(if vl-load-com (vl-load-com))
(if (not *cc-kerf*) (setq *cc-kerf* 2.2))
(if (not *cc-trim*) (setq *cc-trim* 10.0))
(if (not *cc-every*) (setq *cc-every* 1000.0))
(if (not *cc-gap*) (setq *cc-gap* 10.0))
(if (not *cc-jw*) (setq *cc-jw* 20.0))
(if (not *cc-jmax*) (setq *cc-jmax* 100.0))
(setq *cc-tol* 0.5)

(defun c:CCSET (/ k tr)
  (initget 6)
  (setq k (getreal (strcat "\nKerf width mm <" (rtos *cc-kerf* 2 2) ">: ")))
  (if k (setq *cc-kerf* k))
  (initget 4)
  (setq tr (getreal (strcat "\nShorten common line at each end, mm <" (rtos *cc-trim* 2 1) ">: ")))
  (if tr (setq *cc-trim* tr))
  (initget 6)
  (setq tr (getreal (strcat "\nBridge every ... mm of common line <" (rtos *cc-every* 2 0) ">: ")))
  (if tr (setq *cc-every* tr))
  (initget 4)
  (setq tr (getreal (strcat "\nBridge (uncut gap) width mm, 0 = none <" (rtos *cc-gap* 2 1) ">: ")))
  (if tr (setq *cc-gap* tr))
  (princ (strcat "\nCommonCut: kerf " (rtos *cc-kerf* 2 2) " mm, trim " (rtos *cc-trim* 2 1)
                 " mm, bridge " (rtos *cc-gap* 2 1) " mm every " (rtos *cc-every* 2 0) " mm."))
  (princ))

;;; ---- vertices as (x y bulge) -------------------------------------
(defun cc:verts (e / d vs pt)
  (setq d (entget e) vs nil pt nil)
  (foreach g d
    (cond
      ((= (car g) 10)
       (if pt (setq vs (cons (list (car pt) (cadr pt) 0.0) vs)))
       (setq pt (cdr g)))
      ((and (= (car g) 42) pt)
       (setq vs (cons (list (car pt) (cadr pt) (cdr g)) vs) pt nil))))
  (if pt (setq vs (cons (list (car pt) (cadr pt) 0.0) vs)))
  (reverse vs))

(defun cc:area (vs / a n i p q)
  (setq a 0.0 n (length vs) i 0)
  (repeat n
    (setq p (nth i vs) q (nth (rem (1+ i) n) vs))
    (setq a (+ a (- (* (car p) (cadr q)) (* (car q) (cadr p)))))
    (setq i (1+ i)))
  (/ a 2.0))

(defun cc:reverse (vs / n i r p b)
  (setq n (length vs) i 0 r nil)
  (repeat n
    (setq p (nth (- n 1 i) vs)
          b (caddr (nth (rem (+ (- n 2 i) n) n) vs)))
    (setq r (cons (list (car p) (cadr p) (- b)) r))
    (setq i (1+ i)))
  (reverse r))

(defun cc:ccw (vs) (if (< (cc:area vs) 0.0) (cc:reverse vs) vs))

;;; "V" mode works in a frame turned 90 degrees, so bottom becomes left
(defun cc:rot (vs ax)
  (if (= ax "V")
    (mapcar '(lambda (v) (list (cadr v) (- (car v)) (caddr v))) vs)
    vs))
(defun cc:unrot (p ax)
  (if (= ax "V") (list (- (cadr p)) (car p)) (list (car p) (cadr p))))

;;; straight vertical segment furthest to the right ("R") or left ("L")
(defun cc:face (vs side / n i p q best bx bl len)
  (setq n (length vs) i 0 best nil bx nil bl 0.0)
  (repeat n
    (setq p (nth i vs) q (nth (rem (1+ i) n) vs))
    (if (and (equal (caddr p) 0.0 1e-9)
             (equal (car p) (car q) *cc-tol*)
             (> (abs (- (cadr q) (cadr p))) *cc-tol*))
      (progn
        (setq len (abs (- (cadr q) (cadr p))))
        (if (or (null best)
                (if (= side "R") (> (car p) (+ bx *cc-tol*)) (< (car p) (- bx *cc-tol*)))
                (and (equal (car p) bx *cc-tol*) (> len bl)))
          (setq best i bx (car p) bl len))))
    (setq i (1+ i)))
  best)

;;; open path: (x ya) -> vertex i+1 ... vertex i (around) -> (x yb)
(defun cc:path (vs i x ya yb / n r k j v)
  (setq n (length vs) r (list (list x ya 0.0)) k 1)
  (repeat n
    (setq j (rem (+ i k) n) v (nth j vs))
    (setq r (cons (if (= j i) (list (car v) (cadr v) 0.0) v) r))
    (setq k (1+ k)))
  (setq r (cons (list x yb 0.0) r))
  (reverse r))

;;; remove one duplicate or straight-collinear vertex; nil if none
(defun cc:drop1 (vs / n i s p q found r cr dt)
  (setq n (length vs) i 0 found nil)
  (while (and (< i n) (not found))
    (setq s (nth (rem (+ i n -1) n) vs) p (nth i vs) q (nth (rem (1+ i) n) vs))
    (setq cr (- (* (- (car p) (car s)) (- (cadr q) (cadr s)))
                (* (- (cadr p) (cadr s)) (- (car q) (car s))))
          dt (+ (* (- (car p) (car s)) (- (car q) (car p)))
                (* (- (cadr p) (cadr s)) (- (cadr q) (cadr p)))))
    (cond
      ((and (equal (car p) (car q) 1e-6) (equal (cadr p) (cadr q) 1e-6))
       (setq found i))
      ((and (equal (caddr s) 0.0 1e-9) (equal (caddr p) 0.0 1e-9)
            (< (abs cr) (* 1e-4 (max 1.0 (distance (list (car s) (cadr s)) (list (car q) (cadr q))))))
            (> dt 0.0))
       (setq found i)))
    (setq i (1+ i)))
  (if found
    (progn
      (setq r nil i 0)
      (foreach v vs (if (/= i found) (setq r (cons v r))) (setq i (1+ i)))
      (reverse r))
    nil))

(defun cc:clean (vs / r)
  (while (and (> (length vs) 3) (setq r (cc:drop1 vs))) (setq vs r))
  vs)

(defun cc:mkpoly (vs ax lay / d)
  (setq d (list '(0 . "LWPOLYLINE") '(100 . "AcDbEntity") (cons 8 lay)
                '(100 . "AcDbPolyline") (cons 90 (length vs)) '(70 . 1)))
  (foreach v vs
    (setq d (append d (list (cons 10 (cc:unrot v ax)) '(40 . 0.0) '(41 . 0.0) (cons 42 (caddr v))))))
  (entmake d))

(defun cc:layer ()
  (if (not (tblsearch "LAYER" "COMMON_CUT"))
    (entmake '((0 . "LAYER") (100 . "AcDbSymbolTableRecord") (100 . "AcDbLayerTableRecord")
               (2 . "COMMON_CUT") (70 . 0) (62 . 1) (6 . "Continuous")))))

;;; points that describe where an entity is (for the "inside" test)
(defun cc:entpts (d / ty c r pts)
  (setq ty (cdr (assoc 0 d)))
  (cond
    ((member ty '("CIRCLE" "ARC"))
     (setq c (cdr (assoc 10 d)) r (cdr (assoc 40 d)))
     (list (list (- (car c) r) (- (cadr c) r)) (list (+ (car c) r) (+ (cadr c) r))))
    ((= ty "LINE") (list (cdr (assoc 10 d)) (cdr (assoc 11 d))))
    ((= ty "LWPOLYLINE")
     (foreach g d (if (= (car g) 10) (setq pts (cons (cdr g) pts))))
     pts)
    ((assoc 10 d) (list (cdr (assoc 10 d))))
    (T nil)))

;;; move everything lying fully inside box (mn mx) by vector mv (holes, text ...)
(defun cc:move-inside (mn mx skip mv / all i en pts ok ss)
  (setq all (ssget "_X" '((410 . "Model"))) i 0 ss (ssadd))
  (if all
    (repeat (sslength all)
      (setq en (ssname all i))
      (if (not (member en skip))
        (progn
          (setq pts (cc:entpts (entget en)) ok (and pts T))
          (foreach p pts
            (if (not (and (>= (car p) (- (car mn) *cc-tol*)) (>= (cadr p) (- (cadr mn) *cc-tol*))
                          (<= (car p) (+ (car mx) *cc-tol*)) (<= (cadr p) (+ (cadr mx) *cc-tol*))))
              (setq ok nil)))
          (if ok (ssadd en ss))))
      (setq i (1+ i))))
  (if (> (sslength ss) 0)
    (command "_.MOVE" ss "" "_non" '(0.0 0.0) "_non" (list (car mv) (cadr mv))))
  (sslength ss))

;;; sort ((key . ename) ...) by key, smallest first
(defun cc:sort (lst / out x ins r)
  (setq out nil)
  (foreach x lst
    (setq r nil ins nil)
    (foreach y out
      (if (and (not ins) (< (car x) (car y))) (setq r (cons x r) ins T))
      (setq r (cons y r)))
    (if (not ins) (setq r (cons x r)))
    (setq out (reverse r)))
  out)

;;; draw the common line from ya to yb at x. splits = places where other
;;; common lines meet it (part corners). Each stretch between them that is
;;; longer than *cc-every* gets *cc-gap* mm uncut bridges: 1 in its middle
;;; above 1000, 2 from 2000 ... Stretches of 1000 or less get none.
(defun cc:cline (x ya yb ax splits / pts s0 s1 Ls nb k gaps a tot)
  (setq pts (list ya))
  (foreach sv (mapcar 'cdr (cc:sort (mapcar '(lambda (v) (cons v v)) splits)))
    (if (and (> sv (+ ya 1.0)) (< sv (- yb 1.0))) (setq pts (cons sv pts))))
  (setq pts (reverse (cons yb pts)) gaps nil tot 0)
  (while (cdr pts)
    (setq s0 (car pts) s1 (cadr pts) Ls (- s1 s0) k 1
          nb (if (and (> *cc-gap* 0.0) (> Ls *cc-every*)) (fix (/ Ls *cc-every*)) 0))
    (repeat nb
      (setq gaps (cons (+ s0 (/ (* Ls k) (+ nb 1.0))) gaps) k (1+ k)))
    (setq tot (+ tot nb) pts (cdr pts)))
  (setq gaps (reverse gaps) a ya)
  (foreach c gaps
    (cc:seg x a (- c (/ *cc-gap* 2.0)) ax)
    (setq a (+ c (/ *cc-gap* 2.0))))
  (cc:seg x a yb ax)
  tot)

(defun cc:seg (x ya yb ax)
  (entmake (list '(0 . "LINE") '(8 . "COMMON_CUT")
                 (cons 10 (append (cc:unrot (list x ya) ax) '(0.0)))
                 (cons 11 (append (cc:unrot (list x yb) ax) '(0.0))))))

(defun cc:closed (e) (= 1 (logand 1 (cdr (assoc 70 (entget e))))))

(defun cc:avgx (vs) (/ (apply '+ (mapcar 'car vs)) (length vs)))

;;; join shape eR onto shape eL (eL is left / bottom). Returns the new outline or nil.
(defun cc:pair (eL eR ax skip / vL vR iL iR nL nR pL1 pL2 pR1 pR2 Lx Rx Rx2 dx oy0 oy1
                               pathL pathR all lay xm y0 y1 wv bmn bmx newpl)
  (setq vL (cc:ccw (cc:rot (cc:verts eL) ax))
        vR (cc:ccw (cc:rot (cc:verts eR) ax))
        iL (cc:face vL "R")
        iR (cc:face vR "L"))
  (cond
    ((or (null iL) (null iR))
     (princ "\nNo straight facing edges found between two neighbouring shapes.")
     nil)
    (T
     (setq nL (length vL) nR (length vR)
           pL1 (nth iL vL) pL2 (nth (rem (1+ iL) nL) vL)
           pR1 (nth iR vR) pR2 (nth (rem (1+ iR) nR) vR)
           Lx (/ (+ (car pL1) (car pL2)) 2.0)
           Rx (/ (+ (car pR1) (car pR2)) 2.0)
           dx (- (+ Lx *cc-kerf*) Rx)
           Rx2 (+ Rx dx)
           oy0 (max (min (cadr pL1) (cadr pL2)) (min (cadr pR1) (cadr pR2)))
           oy1 (min (max (cadr pL1) (cadr pL2)) (max (cadr pR1) (cadr pR2))))
     (if (< (- oy1 oy0) (* 2.0 *cc-tol*))
       (progn (princ "\nTwo neighbouring shapes do not face each other: stopped there.") nil)
       (progn
         ;; holes, text etc. inside the moving shape go with it
         (setq wv (cc:verts eR)
               bmn (list (apply 'min (mapcar 'car wv)) (apply 'min (mapcar 'cadr wv)))
               bmx (list (apply 'max (mapcar 'car wv)) (apply 'max (mapcar 'cadr wv))))
         (cc:move-inside bmn bmx (append (list eL eR) skip) (cc:unrot (list dx 0.0) ax))
         (setq vR (mapcar '(lambda (v) (list (+ (car v) dx) (cadr v) (caddr v))) vR))
         ;; left path ends at oy0, right path starts at oy0 -> one closed outline
         (setq pathL (if (> (cadr pL2) (cadr pL1))
                       (cc:path vL iL Lx oy1 oy0)
                       (cc:path vL iL Lx oy0 oy1))
               pathR (if (< (cadr pR2) (cadr pR1))
                       (cc:path vR iR Rx2 oy0 oy1)
                       (cc:path vR iR Rx2 oy1 oy0))
               all (cc:clean (append pathL pathR))
               lay "COMMON_CUT")
         (cc:layer)
         (cc:mkpoly all ax lay)
         (setq newpl (entlast))
         (setq xm (+ Lx (/ *cc-kerf* 2.0)))
         (if (> (- oy1 oy0) (+ (* 2.0 *cc-trim*) 1.0))
           (setq y0 (+ oy0 *cc-trim*) y1 (- oy1 *cc-trim*))
           (progn
             (setq y0 oy0 y1 oy1)
             (princ "\nCommon line too short to trim: drawn full length.")))
         (princ (strcat "\n  moved " (rtos (abs dx) 2 2) " mm, common line " (rtos (- y1 y0) 2 1) " mm"))
         (cc:layer)
         (cc:seg xm y0 y1 ax)
         (setq *cc-new* (cons (entlast) *cc-new*))
         (entdel eL)
         (entdel eR)
         newpl)))))

;;; redraw the common lines made in this run with bridges. Lines are NOT
;;; joined across crossings: every line stops *cc-trim* mm short of the
;;; outline and of any other common line, so cut lines never intersect.
(defun cc:finish (/ lst d p q ty c a b out cur gapmax reach nbr sp)
  (setq lst nil gapmax *cc-tol*)  ; no through-lines: lines never cross
  (foreach e *cc-new*
    (if (and e (entget e))
      (progn
        (setq d (entget e) p (cdr (assoc 10 d)) q (cdr (assoc 11 d)))
        (cond
          ((equal (car p) (car q) 1e-6)
           (setq lst (cons (list "V" (car p) (min (cadr p) (cadr q)) (max (cadr p) (cadr q))) lst))
           (entdel e))
          ((equal (cadr p) (cadr q) 1e-6)
           (setq lst (cons (list "H" (cadr p) (min (car p) (car q)) (max (car p) (car q))) lst))
           (entdel e))))))
  ;; sort by type, position, start
  (setq lst (mapcar 'cdr
              (cc:sort (mapcar '(lambda (l)
                                  (cons (+ (if (= (car l) "V") 0.0 1e12)
                                           (* 1e4 (/ (fix (* (cadr l) 10.0)) 10.0))
                                           (* 1e-4 (caddr l)))
                                        l))
                               lst))))
  (setq out nil cur nil)
  (foreach l lst
    (if (and cur (= (car l) (car cur)) (equal (cadr l) (cadr cur) *cc-tol*)
             (<= (caddr l) (+ (cadddr cur) gapmax)))
      (setq cur (list (car cur) (cadr cur) (caddr cur) (max (cadddr cur) (cadddr l))))
      (progn (if cur (setq out (cons cur out))) (setq cur l))))
  (if cur (setq out (cons cur out)))
  (setq reach (+ *cc-trim* *cc-kerf* (* 2.0 *cc-tol*)) nbr 0)
  (foreach l out
    ;; where do perpendicular common lines come up to this one?
    (setq sp nil)
    (foreach m out
      (if (and (/= (car m) (car l))
               (> (cadr m) (caddr l)) (< (cadr m) (cadddr l))
               (>= (cadr l) (- (caddr m) reach)) (<= (cadr l) (+ (cadddr m) reach)))
        (setq sp (cons (cadr m) sp))))
    (setq nbr (+ nbr
                 (if (= (car l) "V")
                   (cc:cline (cadr l) (caddr l) (cadddr l) "H" sp)
                   (cc:cline (cadr l) (- (cadddr l)) (- (caddr l)) "V" (mapcar '- sp))))))
  (if (> nbr 0) (princ (strcat "\n  " (itoa nbr) " bridge(s) added")))
  (setq *cc-new* nil)
  (length out))

;;; bounding box of a polyline's vertices: ((minx miny) (maxx maxy))
(defun cc:vbox (e / v)
  (setq v (cc:verts e))
  (list (list (apply 'min (mapcar 'car v)) (apply 'min (mapcar 'cadr v)))
        (list (apply 'max (mapcar 'car v)) (apply 'max (mapcar 'cadr v)))))

;;; CG: a block of parts in rows and columns
(defun c:CG (/ ss i en lst rows row bx olderr oldecho minx dx rmn rmx outl cur n ok)
  (setq olderr *error* oldecho (getvar "CMDECHO"))
  (defun *error* (msg)
    (command "_.UNDO" "_End")
    (setvar "CMDECHO" oldecho)
    (setq *error* olderr)
    (if (not (wcmatch (strcase msg) "*CANCEL*,*QUIT*")) (princ (strcat "\nCommonCut error: " msg)))
    (princ))
  (princ (strcat "\nCommonCut GRID  kerf " (rtos *cc-kerf* 2 2) " mm, trim " (rtos *cc-trim* 2 1)
                 " mm.  Select the block of parts: "))
  (setq ss (ssget '((0 . "LWPOLYLINE"))) lst nil)
  (if ss
    (progn
      (setq i 0)
      (repeat (sslength ss)
        (setq en (ssname ss i))
        (if (cc:closed en) (setq lst (cons (cons (cadr (car (cc:vbox en))) en) lst)))
        (setq i (1+ i)))))
  (if (< (length lst) 2)
    (princ "\nSelect at least two CLOSED polylines.")
    (progn
      ;; rows: bottom-up; a part joins the row if it overlaps the row's first part by half its height
      (setq lst (mapcar 'cdr (cc:sort lst)) rows nil row nil)
      (foreach e lst
        (setq bx (cc:vbox e))
        (if (and row
                 (> (- (min (cadr (cadr bx)) (cadr (cadr (cc:vbox (car (reverse row))))))
                       (max (cadr (car bx)) (cadr (car (cc:vbox (car (reverse row)))))))
                    (* 0.5 (min (- (cadr (cadr bx)) (cadr (car bx)))
                                (- (cadr (cadr (cc:vbox (car (reverse row)))))
                                   (cadr (car (cc:vbox (car (reverse row))))))))))
          (setq row (cons e row))
          (progn (if row (setq rows (cons (reverse row) rows))) (setq row (list e)))))
      (if row (setq rows (cons (reverse row) rows)))
      (setq rows (reverse rows))
      (setvar "CMDECHO" 0)
      (command "_.UNDO" "_Begin")
      (setq *cc-new* nil n 0 ok T)
      ;; line every row up on the left edge of the block
      (setq minx (apply 'min (mapcar '(lambda (r) (apply 'min (mapcar '(lambda (e) (car (car (cc:vbox e)))) r))) rows)))
      (setq outl nil)
      (foreach r rows
        (setq r (mapcar 'cdr (cc:sort (mapcar '(lambda (e) (cons (car (car (cc:vbox e))) e)) r))))
        (setq dx (- minx (car (car (cc:vbox (car r))))))
        (if (< dx -1e-6)
          (progn
            (setq rmn (list (apply 'min (mapcar '(lambda (e) (car (car (cc:vbox e)))) r))
                            (apply 'min (mapcar '(lambda (e) (cadr (car (cc:vbox e)))) r)))
                  rmx (list (apply 'max (mapcar '(lambda (e) (car (cadr (cc:vbox e)))) r))
                            (apply 'max (mapcar '(lambda (e) (cadr (cadr (cc:vbox e)))) r))))
            (cc:move-inside rmn rmx nil (list dx 0.0))))
        ;; pull the row together left to right
        (setq cur (car r))
        (foreach nx (cdr r)
          (if (and ok cur)
            (progn
              (setq cur (cc:pair cur nx "H" r))
              (if cur (setq n (1+ n)) (setq ok nil)))))
        (if cur (setq outl (append outl (list cur)))))
      ;; pull the rows together bottom to top
      (if ok
        (progn
          (setq cur (car outl))
          (foreach nx (cdr outl)
            (if cur
              (progn
                (setq cur (cc:pair cur nx "V" outl))
                (if cur (setq n (1+ n))))))))
      (setq i (cc:finish))
      (command "_.UNDO" "_End")
      (setvar "CMDECHO" oldecho)
      (princ (strcat "\nCommonCut GRID: " (itoa (length rows)) " row(s), " (itoa i) " common line(s)."))))
  (setq *error* olderr)
  (princ))


;;; ===================================================================
;;;  CJ  joint: one contour around two shapes, connected by a neck
;;; ===================================================================
(defun c:CJW (/ w)
  (initget 6)
  (setq w (getreal (strcat "\nJoint (neck) width mm <" (rtos *cc-jw* 2 1) ">: ")))
  (if w (setq *cc-jw* w))
  (princ (strcat "\nCommonCut joint width " (rtos *cc-jw* 2 1) " mm."))
  (princ))

;;; x on the line p-q at height y
(defun cc:xat (p q y)
  (+ (car p) (* (- y (cadr p)) (/ (- (car q) (car p)) (- (cadr q) (cadr p))))))

;;; open path: point ps -> vertex i+1 ... vertex i (around) -> point pe
(defun cc:path2 (vs i ps pe / n r k j v)
  (setq n (length vs) r (list ps) k 1)
  (repeat n
    (setq j (rem (+ i k) n) v (nth j vs))
    (setq r (cons (if (= j i) (list (car v) (cadr v) 0.0) v) r))
    (setq k (1+ k)))
  (reverse (cons pe r)))

;;; best joint between left shape vL and right shape vR (frame already turned).
;;; Facing edges: straight, parallel (any angle, steeper than 45 deg in this
;;; frame), vL's edge going up, vR's edge going down, vR to the right.
;;; Returns (gap eL eR vL i vR j a b), keeping the better of best and the new one.
(defun cc:jbest (vL vR eL eR w best / nL nR i j p1 p2 q1 q2 l1 l2 cs y0 y1 m a b ga gb gap)
  (setq nL (length vL) nR (length vR) i 0)
  (repeat nL
    (setq p1 (nth i vL) p2 (nth (rem (1+ i) nL) vL))
    (if (and (equal (caddr p1) 0.0 1e-9)
             (> (- (cadr p2) (cadr p1)) *cc-tol*)
             (>= (abs (- (cadr p2) (cadr p1))) (abs (- (car p2) (car p1)))))
      (progn
        (setq j 0)
        (repeat nR
          (setq q1 (nth j vR) q2 (nth (rem (1+ j) nR) vR))
          (if (and (equal (caddr q1) 0.0 1e-9) (> (- (cadr q1) (cadr q2)) *cc-tol*))
            (progn
              (setq l1 (distance (list (car p1) (cadr p1)) (list (car p2) (cadr p2)))
                    l2 (distance (list (car q1) (cadr q1)) (list (car q2) (cadr q2)))
                    cs (/ (+ (* (- (car p2) (car p1)) (- (car q2) (car q1)))
                             (* (- (cadr p2) (cadr p1)) (- (cadr q2) (cadr q1))))
                          (* l1 l2)))
              (if (< cs -0.9998)
                (progn
                  (setq y0 (max (cadr p1) (cadr q2))
                        y1 (min (cadr p2) (cadr q1)))
                  (if (> (- y1 y0) (+ w (* 2.0 *cc-tol*)))
                    (progn
                      (setq m (/ (+ y0 y1) 2.0) a (- m (/ w 2.0)) b (+ m (/ w 2.0))
                            ga (- (cc:xat q1 q2 a) (cc:xat p1 p2 a))
                            gb (- (cc:xat q1 q2 b) (cc:xat p1 p2 b))
                            gap (/ (+ ga gb) 2.0))
                      (if (and (> ga *cc-tol*) (> gb *cc-tol*) (<= gap *cc-jmax*)
                               (or (null best) (< gap (car best))))
                        (setq best (list gap eL eR vL i vR j a b)))))))))
          (setq j (1+ j)))))
    (setq i (1+ i)))
  best)

;;; joint geometry of eA/eB in frame ax (either may be the left one), or nil
(defun cc:jgeom (eA eB ax w / vA vB best)
  (setq vA (cc:ccw (cc:rot (cc:verts eA) ax))
        vB (cc:ccw (cc:rot (cc:verts eB) ax))
        best (cc:jbest vA vB eA eB w nil)
        best (cc:jbest vB vA eB eA w best))
  best)

;;; build the joined contour; returns the new polyline.
;;; The two neck lines are horizontal in the frame (horizontal or vertical in
;;; the drawing), w apart.
(defun cc:joint (g ax w / eL eR vL i vR j a b p1 p2 q1 q2 pathL pathR all lay)
  (setq eL (nth 1 g) eR (nth 2 g) vL (nth 3 g) i (nth 4 g) vR (nth 5 g) j (nth 6 g)
        a (nth 7 g) b (nth 8 g)
        p1 (nth i vL) p2 (nth (rem (1+ i) (length vL)) vL)
        q1 (nth j vR) q2 (nth (rem (1+ j) (length vR)) vR))
  (setq pathL (cc:path2 vL i (list (cc:xat p1 p2 b) b 0.0) (list (cc:xat p1 p2 a) a 0.0))
        pathR (cc:path2 vR j (list (cc:xat q1 q2 a) a 0.0) (list (cc:xat q1 q2 b) b 0.0))
        all (cc:clean (append pathL pathR))
        lay "COMMON_CUT")
         (cc:layer)
  (cc:mkpoly all ax lay)
  (entdel eL)
  (entdel eR)
  (entlast))

;;; list without item x
(defun cc:remove (x lst / r)
  (foreach y lst (if (not (equal x y)) (setq r (cons y r))))
  (reverse r))

(defun c:CJ (/ ss i en lst cur best g ax gg olderr oldecho n)
  (setq olderr *error* oldecho (getvar "CMDECHO"))
  (defun *error* (msg)
    (command "_.UNDO" "_End")
    (setvar "CMDECHO" oldecho)
    (setq *error* olderr)
    (if (not (wcmatch (strcase msg) "*CANCEL*,*QUIT*")) (princ (strcat "\nCommonCut error: " msg)))
    (princ))
  (princ (strcat "\nCommonCut JOINT  width " (rtos *cc-jw* 2 1)
                 " mm (CJW to change).  Select the shapes to join: "))
  (setq ss (ssget '((0 . "LWPOLYLINE"))) lst nil)
  (if ss
    (progn
      (setq i 0)
      (repeat (sslength ss)
        (setq en (ssname ss i))
        (if (cc:closed en) (setq lst (cons en lst)))
        (setq i (1+ i)))))
  (if (< (length lst) 2)
    (princ "\nSelect at least two CLOSED polylines.")
    (progn
      (setvar "CMDECHO" 0)
      (command "_.UNDO" "_Begin")
      ;; start from the bottom-left shape, then keep joining the nearest facing shape
      (setq lst (mapcar 'cdr (cc:sort (mapcar '(lambda (e) (cons (+ (car (car (cc:vbox e)))
                                                                     (cadr (car (cc:vbox e)))) e)) lst)))
            cur (car lst) lst (cdr lst) n 0)
      (while (and cur lst)
        (setq best nil)
        (foreach e lst
          (foreach ax '("H" "V")
            (setq gg (cc:jgeom cur e ax *cc-jw*))
            (if (and gg (or (null best) (< (car gg) (car (car best)))))
              (setq best (list gg ax e)))))
        (if best
          (progn
            (setq cur (cc:joint (car best) (cadr best) *cc-jw*)
                  lst (cc:remove (caddr best) lst)
                  n (1+ n)))
          (progn
            (princ (strcat "\n" (itoa (length lst))
                           " shape(s) not joined: no straight facing edge long enough for the joint."))
            (setq cur nil))))
      (command "_.UNDO" "_End")
      (setvar "CMDECHO" oldecho)
      (princ (strcat "\nCommonCut JOINT: " (itoa n) " joint(s) made."))))
  (setq *error* olderr)
  (princ))

(princ "\nCommonCut loaded: CG = common cut (row, column or grid), CJ = joint, CJW = joint width, CCSET = settings.")
(princ)
