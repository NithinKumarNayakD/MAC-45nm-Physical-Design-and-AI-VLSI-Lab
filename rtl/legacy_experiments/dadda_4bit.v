module dadda_4bit (
    input  [3:0] a,
    input  [3:0] b,
    output [7:0] product
);

    // -----------------------------
    // PARTIAL PRODUCTS
    // -----------------------------

    wire p00, p01, p02, p03;
    wire p10, p11, p12, p13;
    wire p20, p21, p22, p23;
    wire p30, p31, p32, p33;

    assign p00 = a[0] & b[0];
    assign p01 = a[0] & b[1];
    assign p02 = a[0] & b[2];
    assign p03 = a[0] & b[3];

    assign p10 = a[1] & b[0];
    assign p11 = a[1] & b[1];
    assign p12 = a[1] & b[2];
    assign p13 = a[1] & b[3];

    assign p20 = a[2] & b[0];
    assign p21 = a[2] & b[1];
    assign p22 = a[2] & b[2];
    assign p23 = a[2] & b[3];

    assign p30 = a[3] & b[0];
    assign p31 = a[3] & b[1];
    assign p32 = a[3] & b[2];
    assign p33 = a[3] & b[3];


    // -----------------------------
    // DADDA STAGE 1
    // Target height = 3
    // -----------------------------

    // Column 3
    wire s31, c31;

    full_adder fa1 (
        .a(p30),
        .b(p21),
        .cin(p12),
        .sum(s31),
        .cout(c31)
    );

    // Column 4
    wire s41, c41;

    full_adder fa2 (
        .a(p31),
        .b(p22),
        .cin(p13),
        .sum(s41),
        .cout(c41)
    );


    // -----------------------------
    // DADDA STAGE 2
    // Target height = 2
    // -----------------------------

    // Column 2
    wire s2, c2;

    full_adder fa3 (
        .a(p20),
        .b(p11),
        .cin(p02),
        .sum(s2),
        .cout(c2)
    );

    // Column 3
    wire s3, c3;

    full_adder fa4 (
        .a(s31),
        .b(p03),
        .cin(c2),
        .sum(s3),
        .cout(c3)
    );

    // Column 4
    wire s4, c4;

    full_adder fa5 (
        .a(s41),
        .b(c31),
        .cin(c3),
        .sum(s4),
        .cout(c4)
    );

    // Column 5
    wire s5, c5;

    full_adder fa6 (
        .a(p32),
        .b(p23),
        .cin(c41),
        .sum(s5),
        .cout(c5)
    );


    // -----------------------------
    // FINAL TWO ROWS
    // -----------------------------

    wire [7:0] row1;
    wire [7:0] row2;

    assign row1[0] = p00;
    assign row1[1] = p10;
    assign row1[2] = s2;
    assign row1[3] = s3;
    assign row1[4] = s4;
    assign row1[5] = s5;
    assign row1[6] = p33;
    assign row1[7] = 1'b0;

    assign row2[0] = 1'b0;
    assign row2[1] = p01;
    assign row2[2] = 1'b0;
    assign row2[3] = 1'b0;
    assign row2[4] = 1'b0;
    assign row2[5] = c4;
    assign row2[6] = c5;
    assign row2[7] = 1'b0;


    // Final addition
    assign product = row1 + row2;

endmodule