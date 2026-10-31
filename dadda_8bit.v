module dadda_8bit (
    input  [7:0] a,
    input  [7:0] b,
    output [15:0] product
);

    // =========================================================
    // PARTIAL PRODUCTS
    // =========================================================

    wire p00, p01, p02, p03, p04, p05, p06, p07;
    wire p10, p11, p12, p13, p14, p15, p16, p17;
    wire p20, p21, p22, p23, p24, p25, p26, p27;
    wire p30, p31, p32, p33, p34, p35, p36, p37;
    wire p40, p41, p42, p43, p44, p45, p46, p47;
    wire p50, p51, p52, p53, p54, p55, p56, p57;
    wire p60, p61, p62, p63, p64, p65, p66, p67;
    wire p70, p71, p72, p73, p74, p75, p76, p77;

    assign p00 = a[0] & b[0];
    assign p01 = a[0] & b[1];
    assign p02 = a[0] & b[2];
    assign p03 = a[0] & b[3];
    assign p04 = a[0] & b[4];
    assign p05 = a[0] & b[5];
    assign p06 = a[0] & b[6];
    assign p07 = a[0] & b[7];

    assign p10 = a[1] & b[0];
    assign p11 = a[1] & b[1];
    assign p12 = a[1] & b[2];
    assign p13 = a[1] & b[3];
    assign p14 = a[1] & b[4];
    assign p15 = a[1] & b[5];
    assign p16 = a[1] & b[6];
    assign p17 = a[1] & b[7];

    assign p20 = a[2] & b[0];
    assign p21 = a[2] & b[1];
    assign p22 = a[2] & b[2];
    assign p23 = a[2] & b[3];
    assign p24 = a[2] & b[4];
    assign p25 = a[2] & b[5];
    assign p26 = a[2] & b[6];
    assign p27 = a[2] & b[7];

    assign p30 = a[3] & b[0];
    assign p31 = a[3] & b[1];
    assign p32 = a[3] & b[2];
    assign p33 = a[3] & b[3];
    assign p34 = a[3] & b[4];
    assign p35 = a[3] & b[5];
    assign p36 = a[3] & b[6];
    assign p37 = a[3] & b[7];

    assign p40 = a[4] & b[0];
    assign p41 = a[4] & b[1];
    assign p42 = a[4] & b[2];
    assign p43 = a[4] & b[3];
    assign p44 = a[4] & b[4];
    assign p45 = a[4] & b[5];
    assign p46 = a[4] & b[6];
    assign p47 = a[4] & b[7];

    assign p50 = a[5] & b[0];
    assign p51 = a[5] & b[1];
    assign p52 = a[5] & b[2];
    assign p53 = a[5] & b[3];
    assign p54 = a[5] & b[4];
    assign p55 = a[5] & b[5];
    assign p56 = a[5] & b[6];
    assign p57 = a[5] & b[7];

    assign p60 = a[6] & b[0];
    assign p61 = a[6] & b[1];
    assign p62 = a[6] & b[2];
    assign p63 = a[6] & b[3];
    assign p64 = a[6] & b[4];
    assign p65 = a[6] & b[5];
    assign p66 = a[6] & b[6];
    assign p67 = a[6] & b[7];

    assign p70 = a[7] & b[0];
    assign p71 = a[7] & b[1];
    assign p72 = a[7] & b[2];
    assign p73 = a[7] & b[3];
    assign p74 = a[7] & b[4];
    assign p75 = a[7] & b[5];
    assign p76 = a[7] & b[6];
    assign p77 = a[7] & b[7];


    // =========================================================
    // DADDA REDUCTION
    // =========================================================

    // Stage 1 : target height = 6

    wire h1s, h1c;
    half_adder HA1 (
        .a(p06),
        .b(p15),
        .sum(h1s),
        .carry(h1c)
    );

    wire s1, c1;
    full_adder FA1 (
        .a(h1c),
        .b(p07),
        .cin(p16),
        .sum(s1),
        .cout(c1)
    );

    wire h2s, h2c;
    half_adder HA2 (
        .a(s1),
        .b(p25),
        .sum(h2s),
        .carry(h2c)
    );

    wire s2, c2;
    full_adder FA2 (
        .a(h2c),
        .b(c1),
        .cin(p17),
        .sum(s2),
        .cout(c2)
    );

    wire h3s, h3c;
    half_adder HA3 (
        .a(s2),
        .b(p26),
        .sum(h3s),
        .carry(h3c)
    );

    wire s3, c3;
    full_adder FA3 (
        .a(h3c),
        .b(c2),
        .cin(p27),
        .sum(s3),
        .cout(c3)
    );


    // =========================================================
    // Stage 2 : target height = 4
    // =========================================================

    wire h4s, h4c;
    half_adder HA4 (
        .a(p04),
        .b(p13),
        .sum(h4s),
        .carry(h4c)
    );

    wire s4, c4;
    full_adder FA4 (
        .a(h4c),
        .b(p05),
        .cin(p14),
        .sum(s4),
        .cout(c4)
    );

    wire h5s, h5c;
    half_adder HA5 (
        .a(s4),
        .b(p23),
        .sum(h5s),
        .carry(h5c)
    );

    wire s5, c5;
    full_adder FA5 (
        .a(h5c),
        .b(c4),
        .cin(h1s),
        .sum(s5),
        .cout(c5)
    );

    wire s6, c6;
    full_adder FA6 (
        .a(s5),
        .b(p24),
        .cin(p33),
        .sum(s6),
        .cout(c6)
    );

    wire s7, c7;
    full_adder FA7 (
        .a(c6),
        .b(c5),
        .cin(h2s),
        .sum(s7),
        .cout(c7)
    );

    wire s8, c8;
    full_adder FA8 (
        .a(s7),
        .b(p34),
        .cin(p43),
        .sum(s8),
        .cout(c8)
    );

    wire s9, c9;
    full_adder FA9 (
        .a(c8),
        .b(c7),
        .cin(h3s),
        .sum(s9),
        .cout(c9)
    );

    wire s10, c10;
    full_adder FA10 (
        .a(s9),
        .b(p35),
        .cin(p44),
        .sum(s10),
        .cout(c10)
    );

    wire s11, c11;
    full_adder FA11 (
        .a(c10),
        .b(c9),
        .cin(s3),
        .sum(s11),
        .cout(c11)
    );

    wire s12, c12;
    full_adder FA12 (
        .a(s11),
        .b(p36),
        .cin(p45),
        .sum(s12),
        .cout(c12)
    );

    wire s13, c13;
    full_adder FA13 (
        .a(c12),
        .b(c11),
        .cin(c3),
        .sum(s13),
        .cout(c13)
    );

    wire s14, c14;
    full_adder FA14 (
        .a(s13),
        .b(p37),
        .cin(p46),
        .sum(s14),
        .cout(c14)
    );

    wire s15, c15;
    full_adder FA15 (
        .a(c14),
        .b(c13),
        .cin(p47),
        .sum(s15),
        .cout(c15)
    );


    // =========================================================
    // Stage 3 : target height = 3
    // =========================================================

    wire h6s, h6c;

    half_adder HA6 (
        .a(p03),
        .b(p12),
        .sum(h6s),
        .carry(h6c)
    );

    wire s16, c16;
    full_adder FA16 (
        .a(h6c),
        .b(h4s),
        .cin(p22),
        .sum(s16),
        .cout(c16)
    );

    wire s17, c17;
    full_adder FA17 (
        .a(c16),
        .b(h5s),
        .cin(p32),
        .sum(s17),
        .cout(c17)
    );

    wire s18, c18;
    full_adder FA18 (
        .a(c17),
        .b(s6),
        .cin(p42),
        .sum(s18),
        .cout(c18)
    );

    wire s19, c19;
    full_adder FA19 (
        .a(c18),
        .b(s8),
        .cin(p52),
        .sum(s19),
        .cout(c19)
    );

    wire s20, c20;
    full_adder FA20 (
        .a(c19),
        .b(s10),
        .cin(p53),
        .sum(s20),
        .cout(c20)
    );

    wire s21, c21;
    full_adder FA21 (
        .a(c20),
        .b(s12),
        .cin(p54),
        .sum(s21),
        .cout(c21)
    );

    wire s22, c22;
    full_adder FA22 (
        .a(c21),
        .b(s14),
        .cin(p55),
        .sum(s22),
        .cout(c22)
    );

    wire s23, c23;
    full_adder FA23 (
        .a(c22),
        .b(s15),
        .cin(p56),
        .sum(s23),
        .cout(c23)
    );

    wire s24, c24;
    full_adder FA24 (
        .a(c23),
        .b(c15),
        .cin(p57),
        .sum(s24),
        .cout(c24)
    );


    // =========================================================
    // Stage 4 : target height = 2
    // =========================================================

    wire h7s, h7c;

    half_adder HA7 (
        .a(p02),
        .b(p11),
        .sum(h7s),
        .carry(h7c)
    );

    wire s25, c25;
    full_adder FA25 (
        .a(h7c),
        .b(h6s),
        .cin(p21),
        .sum(s25),
        .cout(c25)
    );

    wire s26, c26;
    full_adder FA26 (
        .a(c25),
        .b(s16),
        .cin(p31),
        .sum(s26),
        .cout(c26)
    );

    wire s27, c27;
    full_adder FA27 (
        .a(c26),
        .b(s17),
        .cin(p41),
        .sum(s27),
        .cout(c27)
    );

    wire s28, c28;
    full_adder FA28 (
        .a(c27),
        .b(s18),
        .cin(p51),
        .sum(s28),
        .cout(c28)
    );

    wire s29, c29;
    full_adder FA29 (
        .a(c28),
        .b(s19),
        .cin(p61),
        .sum(s29),
        .cout(c29)
    );

    wire s30, c30;
    full_adder FA30 (
        .a(c29),
        .b(s20),
        .cin(p62),
        .sum(s30),
        .cout(c30)
    );

    wire s31, c31;
    full_adder FA31 (
        .a(c30),
        .b(s21),
        .cin(p63),
        .sum(s31),
        .cout(c31)
    );

    wire s32, c32;
    full_adder FA32 (
        .a(c31),
        .b(s22),
        .cin(p64),
        .sum(s32),
        .cout(c32)
    );

    wire s33, c33;
    full_adder FA33 (
        .a(c32),
        .b(s23),
        .cin(p65),
        .sum(s33),
        .cout(c33)
    );

    wire s34, c34;
    full_adder FA34 (
        .a(c33),
        .b(s24),
        .cin(p66),
        .sum(s34),
        .cout(c34)
    );

    wire s35, c35;
    full_adder FA35 (
        .a(c34),
        .b(c24),
        .cin(p67),
        .sum(s35),
        .cout(c35)
    );


    // =========================================================
    // FINAL TWO ROWS
    // =========================================================

    wire [15:0] row0;
    wire [15:0] row1;

    assign row0[0]  = p00;
    assign row0[1]  = p10;
    assign row0[2]  = p20;
    assign row0[3]  = p30;
    assign row0[4]  = p40;
    assign row0[5]  = p50;
    assign row0[6]  = p60;
    assign row0[7]  = p70;
    assign row0[8]  = p71;
    assign row0[9]  = p72;
    assign row0[10] = p73;
    assign row0[11] = p74;
    assign row0[12] = p75;
    assign row0[13] = p76;
    assign row0[14] = p77;
    assign row0[15] = 1'b0;

    assign row1[0]  = 1'b0;
    assign row1[1]  = p01;
    assign row1[2]  = h7s;
    assign row1[3]  = s25;
    assign row1[4]  = s26;
    assign row1[5]  = s27;
    assign row1[6]  = s28;
    assign row1[7]  = s29;
    assign row1[8]  = s30;
    assign row1[9]  = s31;
    assign row1[10] = s32;
    assign row1[11] = s33;
    assign row1[12] = s34;
    assign row1[13] = s35;
    assign row1[14] = c35;
    assign row1[15] = 1'b0;

    // Final addition
    assign product = row0 + row1;

endmodule