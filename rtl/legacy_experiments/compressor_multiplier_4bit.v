module compressor_multiplier_4bit (
    input  [3:0] a,
    input  [3:0] b,
    output [7:0] product
);

    wire [3:0] pp0;
    wire [3:0] pp1;
    wire [3:0] pp2;
    wire [3:0] pp3;

    assign pp0 = a & {4{b[0]}};
    assign pp1 = a & {4{b[1]}};
    assign pp2 = a & {4{b[2]}};
    assign pp3 = a & {4{b[3]}};

    /*
     * Column 2:
     * pp0[2], pp1[1], pp2[0]
     */
    wire s2;
    wire c2;

    full_adder fa_col2 (
        .a(pp0[2]),
        .b(pp1[1]),
        .cin(pp2[0]),
        .sum(s2),
        .cout(c2)
    );

    /*
     * Column 3:
     * pp0[3], pp1[2], pp2[1], pp3[0]
     *
     * 4:2 compressor
     */
    wire s3;
    wire c3;
    wire cout3;

    compressor_4to2 comp_col3 (
        .x1(pp0[3]),
        .x2(pp1[2]),
        .x3(pp2[1]),
        .x4(pp3[0]),
        .cin(1'b0),
        .sum(s3),
        .carry(c3),
        .cout(cout3)
    );

    /*
     * Final product
     *
     * Lower columns are directly formed.
     * Reduced carries are included in their
     * corresponding weighted positions.
     */

    assign product[0] = pp0[0];

    assign product[1] = pp0[1] ^ pp1[0];

    assign product[2] = s2;

    assign product[3] = s3;

    assign product[4] =
            pp1[3] ^
            pp2[2] ^
            pp3[1] ^
            c2 ^
            c3 ^
            cout3;

    assign product[5] =
            pp2[3] ^
            pp3[2];

    assign product[6] =
            pp3[3];

    assign product[7] = 1'b0;

endmodule